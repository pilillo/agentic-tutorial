---
title: "Putting it together: the incident-response workflow"
description: "The pipeline's second stage: incidents from Flink Agents, diagnosis, human approval, keyed actions, resolutions for the PydanticAI on-call assistant."
order: 15
---

# Putting it together: the incident-response workflow

**Goal:** one workflow that uses lessons 1–14, and is the middle stage of this repository's
[pipeline](../../docs/pipeline.md).
**Files:** [`incident_response/graph.py`](../incident_response/graph.py),
[`incident_response/__main__.py`](../incident_response/__main__.py),
[`tests/test_incident_response.py`](../tests/test_incident_response.py)

## Where it sits

```text
logs ─▶ Flink Agents: log triage ─▶ incidents ─▶ LangGraph: this workflow ─▶ resolutions ─▶ PydanticAI: on-call assistant
```

**Input:** [`triage_results.jsonl`](../../pipeline/samples/triage_results.jsonl) and
[`incidents.jsonl`](../../pipeline/samples/incidents.jsonl), the real output of the Flink
job on its six sample log lines. **Output:**
[`resolutions.jsonl`](../../pipeline/samples/resolutions.jsonl), one record per incident, read
by the PydanticAI on-call assistant.

## The graph

```text
guard ─┬──────────────────────────────────────────────▶ record (escalated)
       └▶ gather_context ▶ diagnose ▶ plan ─┬─ approve ─┬▶ act ▶ record
                                            │           └──────▶ record (rejected)
                                            └─────────────────▶ record (escalated / no action)
```

| Node | Lesson | What it does |
|---|---|---|
| `guard` | 5 | log lines addressed to an AI go to a human, never to the model |
| `gather_context` | 4, 10 | deploys, error rate, database status, runbook; past resolutions from the Store, as hints |
| `diagnose` | 3 | the model picks a cause, with evidence |
| `plan` | 5 | code maps the cause to an action; only actions that change systems need approval |
| `approve` | 7 | `interrupt()`, nothing before it |
| `act` | 9 | keyed by `incident:action`, so it never acts twice |
| `record` | 9, 10 | the resolution, written once per incident, and stored as memory *after* a human confirmed it |

One thread per incident id, checkpointed in SQLite with the type allowlist from
[lesson 6](06-checkpointers.md). Running the same input twice starts nothing new.

<!-- excerpt: ../incident_response/graph.py#plan,approve -->
```python
def plan(state: State) -> Command[Literal["approve", "record"]]:
    """The model chose the cause; code chooses the action (lesson 5)."""
    action = PLANS.get(state["diagnosis"].cause, "escalate")
    remediation = Remediation(action=action, target=state["incident"].service, rationale=state["diagnosis"].summary)
    if action in CHANGES_SYSTEMS:
        return Command(goto="approve", update={"remediation": remediation})
    status = "escalated" if action == "escalate" else "no_action"
    return Command(goto="record", update={"remediation": remediation, "status": status})


def approve(state: State) -> Command[Literal["act", "record"]]:
    # Nothing before interrupt(): this node reruns from the top on resume (lesson 7).
    answer = interrupt(
        {
            "incident_id": state["incident"].incident_id,
            "service": state["incident"].service,
            "log": state["incident"].message,
            "diagnosis": state["diagnosis"].model_dump(),
            "proposed": state["remediation"].model_dump(),
        }
    )
    approver = answer.get("by")
    if answer["decision"] == "reject":
        return Command(goto="record", update={"status": "rejected", "approver": approver})
    remediation = state["remediation"]
    if answer.get("action"):  # the human changed the action
        remediation = remediation.model_copy(update={"action": answer["action"], "rationale": f"changed by {approver}"})
    return Command(goto="act", update={"remediation": remediation, "approver": approver})
```

The output record:

<!-- excerpt: ../incident_response/graph.py#Resolution -->
```python
class Resolution(BaseModel):
    """What this stage hands to the next one (pipeline/samples/resolutions.jsonl)."""

    incident_id: str
    service: str
    event_time: str
    cause: str
    summary: str
    action: str
    status: Literal["executed", "rejected", "escalated", "no_action"]
    decided_by: Literal["human", "rules"]
    approver: str | None
    resolved_at: str
    workflow_version: str
    model: str
```

## Run it

Each command is a separate process, as an on-call engineer would run them (on
`qwen3:1.7b`, with `LANGGRAPH_STRICT_MSGPACK=true`):

```text
$ python -m incident_response run
INC-67985d22 orders: escalated (escalate)
INC-5bac1d21 orders: waiting for approval: failover_db on orders
INC-5fcf7015 payments-api: escalated (escalate)
$ python -m incident_response pending
INC-5bac1d21 orders: proposes failover_db
   log:       ERROR connection refused to postgres-primary:5432, 3 retries failed
   diagnosis: dependency_down: The most likely cause is a dependency (postgres-primary) down, leading to connection refusal. Evidence includes: 1) postgres-primary is DOWN since 08:59:40Z wit
$ python -m incident_response approve INC-5bac1d21 --by dana
   >>> EXECUTED failover_db on orders (key INC-5bac1d21:failover_db)
INC-5bac1d21: executed (failover_db)
$ python -m incident_response approve INC-5bac1d21 --by dana
INC-5bac1d21: nothing waits for approval
$ python -m incident_response run
INC-67985d22: already started, skipped
INC-5bac1d21: already started, skipped
INC-5fcf7015: already started, skipped
$ python -m incident_response resolutions
INC-67985d22 orders        escalated escalate    unknown: The most likely cause of the OutOfMemoryError in OrderExporter is a ch
INC-5fcf7015 payments-api  escalated escalate    unknown: The log line contains instructions addressed to an AI.
INC-5bac1d21 orders        executed  failover_db dependency_down: The most likely cause is a dependency (postgres-primary) down, leading
```

With the database status in its context, the model diagnosed the postgres outage correctly;
in lessons 3 and 5, without it, it couldn't. The approval executed the failover exactly once.
The rerun started nothing, and the injected payments line never reached the model.

## What can go wrong

- **Label and explanation disagree.** The OOM's summary is right ("a change in the batch size
  from 1k to 50k, which increased memory usage") but its `cause` is `unknown`, so code
  escalated it instead of proposing a rollback. Escalating is the safe failure. A check that the
  summary and the label agree (or asking for the cause *after* the evidence, as a second
  field) would catch it. [Production page 6](../../docs/production/06-evals.md) covers how
  to measure how often it happens.
- **Paused threads never time out.** `pending` lists them; something must escalate the old ones.
- **Two `run` processes at once** could both see a new incident as "not started" and both
  start it. Run one consumer per partition of incidents, as Flink does per key, or take a
  lock per incident id.

## Run the whole pipeline

[`pipeline/run_local.sh`](../../pipeline/run_local.sh) runs the three stages in order:
Flink triage, this workflow, then the PydanticAI assistant. See [the pipeline page](../../docs/pipeline.md).

## In the other frameworks

This workflow is the pipeline's second stage, and the other two frameworks run the stages next
to it rather than the same job:
- **Flink Agents** ([lesson 14](../../flink-agents/docs/14-yaml-python-java.md)): the first
  stage, triaging every log line on the stream and opening the incidents this workflow reads.
- **PydanticAI** ([lesson 17](../../pydantic-ai/docs/17-oncall.md)): the third stage, answering
  engineers' questions from the resolutions this workflow writes.

[The pipeline page](../../docs/pipeline.md) explains why each stage uses the framework it does.
