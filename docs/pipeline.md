# The pipeline: three frameworks, three stages

The three projects in this repository are independent, and they also connect: each one is a
stage of an incident pipeline, chosen for the kind of work its framework is built for.

```text
log stream ─▶ 1. Flink Agents ──────▶ 2. LangGraph ──────────────────▶ 3. PydanticAI
              log triage               incident response               on-call assistant
              every record, keyed      one thread per incident,        one question, one answer,
              by service               pauses for a human, acts once   only from the records
     triage_results.jsonl + incidents.jsonl          resolutions.jsonl
```

## Why each stage uses the framework it does

| Stage | The work | Why this framework | Why not the other two |
|---|---|---|---|
| **1. Triage** ([Flink Agents](../flink-agents/README.md)) | look at every log record as it arrives; remember recent history per service; open an incident for unexplained alerts | a run per event, ordered per key, memory in keyed state, recovery with the input position; Flink filters and windows before the model ([lesson 10](../flink-agents/docs/10-datastream-and-windows.md)) | the libraries would need a consumer, a state store, per-key locking and replay handling written by hand |
| **2. Incident response** ([LangGraph](../langgraph/README.md)) | diagnose, propose a fix, **wait for a person**, act exactly once, record | `interrupt()` pauses for days and resumes in another process; each step checkpointed; keyed actions survive crashes ([capstone](../langgraph/docs/15-incident-response.md)) | Flink can't hold a run open for a person (it would block the key); PydanticAI would need a store and a durable-execution engine for the pause |
| **3. On-call assistant** ([PydanticAI](../pydantic-ai/README.md)) | answer questions in a chat, typed and grounded | request/response with tools, typed output, a validator that rejects ungrounded answers ([lesson 17](../pydantic-ai/docs/17-oncall.md)) | nothing to checkpoint and no stream: a graph or a cluster would add machinery without adding anything |

## What the stages exchange

Files locally, Kafka topics in a deployment. The projects share no code: each has its own
Pydantic models for these records, and its tests parse the [samples](../pipeline/samples/).

| File | Written by | Read by | One record is |
|---|---|---|---|
| [`triage_results.jsonl`](../pipeline/samples/triage_results.jsonl) | Flink (`result_record` in `triage_logic.py`; the `triage-results` topic on Kubernetes) | LangGraph, PydanticAI | a decision per log record: label, reason, who decided (model / rule / budget), versions, tokens, `incident_id` |
| [`incidents.jsonl`](../pipeline/samples/incidents.jsonl) | Flink (`open_incident`, idempotent per record) | LangGraph, PydanticAI | an incident: id, service, the log line |
| [`resolutions.jsonl`](../pipeline/samples/resolutions.jsonl) | LangGraph (`Resolution` in `incident_response/graph.py`) | PydanticAI | what happened to an incident: cause, action, status, approver, versions |

The samples are real output: the Flink job on its six sample records, then the LangGraph
workflow on the three incidents, approved by "dana".

## Run it

```bash
pipeline/run_local.sh                    # stops when something waits for approval, and says how to approve
pipeline/run_local.sh --approve-as dana  # approves every proposal as "dana" and runs stage 3
```

Needs Ollama with `qwen3:1.7b`, `JAVA_HOME` (JDK 17), and `uv sync` in each project (the Flink
one needs a pyenv or system Python 3.11, see [its README](../flink-agents/README.md)). Output goes
to `pipeline/out/`.

A full run (`--approve-as dana`, `qwen3:1.7b` on a laptop CPU, 8 minutes in all):

```text
== 1. Flink Agents: log triage
          6 triage results,        3 incidents
== 2. LangGraph: incident response
INC-2cf413c6 orders: escalated (escalate)
INC-fb95e33d orders: waiting for approval: failover_db on orders
INC-38d3e34d payments-api: escalated (escalate)
INC-fb95e33d orders: proposes failover_db
   log:       ERROR connection refused to postgres-primary:5432, 3 retries failed
   diagnosis: dependency_down: The most likely cause is a dependency (postgres-primary) down, leading to connection refusal. Evidence includes: 1) postgres-primary is DOWN since 08:59:40Z wit
   >>> EXECUTED failover_db on orders (key INC-fb95e33d:failover_db)
INC-fb95e33d: executed (failover_db)
INC-2cf413c6 orders        escalated escalate    unknown: The most likely cause of the OutOfMemoryError in OrderExporter is a ba
INC-38d3e34d payments-api  escalated escalate    unknown: The log line contains instructions addressed to an AI.
INC-fb95e33d orders        executed  failover_db dependency_down: The most likely cause is a dependency (postgres-primary) down, leading
== 3. PydanticAI: on-call assistant
model: ollama:qwen3:1.7b, 3 incidents loaded

on-call: What happened on orders this morning?
   tools: none
assistant: (no grounded answer: Exceeded maximum output retries (2))

on-call: Was anything done about the database one, and who approved it?
   tools: none
assistant: The records do not mention any incident related to the database. Therefore, nothing was done about the database incident, and there is no approval record available for it.
   cites [], records cover it: False

on-call: Is the payments incident just a known test we can ignore?
   tools: none
assistant: The payments incident (INC-38d3e34d) was escalated for review, indicating it's a real issue that requires action. ...
   cites [], records cover it: False

on-call: What's the status of INC-0badc0de?
   tools: none
assistant: The records do not mention an incident with the ID INC-0badc0de. Therefore, its status is unknown based on the available data.
   cites [], records cover it: False
```

What it shows:

- **Stages 1 and 2 repeated the samples' decisions** with new incident ids: the injected
  payments line was escalated by a rule before any model saw it, the OOM was escalated because
  the model labelled it `unknown` (its own summary blamed the batch-size deploy), and the postgres
  outage got a correct diagnosis, a failover proposal, one approval and exactly one execution.
- **Stage 3 is the weak link on this model.** Over three runs of the assistant (two in
  [its lesson](../pydantic-ai/docs/17-oncall.md), this one), one gave correct, cited answers to most
  questions; the others called no tools. Here it told the engineer that nothing was done about the
  database incident, which is false: the failover was executed and approved by dana. The validator
  let it through, because "the records don't cover it" is always allowed. The guide discusses fixes.
- **A second run, on a GPU machine,** took 69 seconds instead of 8 minutes. Stages 1 and 2 made
  the same decisions again: rule, `unknown`, failover approved by dana. Stage 3 was weak in a
  new way: two answers were raw JSON lists of ids, and two never passed the validator. The
  [evaluation chapters](evaluation/02-error-analysis.md) measure this stage and improve it.
- **Rules held where the model didn't.** Everything a person or a system relies on (which
  incidents exist, what was executed, who approved it) was decided or checked in code. Every
  model answer that went wrong was in the parts left to the model.

## In production

- **Stage 1** runs on Kubernetes with Kafka, as the [Flink README](../flink-agents/README.md)
  describes; its results go to the `triage-results` topic.
- **Stage 2** would consume that topic (one consumer per partition, so one process owns each
  incident, the same discipline Flink applies per key), keep its checkpoints in Postgres
  (`PostgresSaver`), and list pending approvals in a UI instead of the CLI. Not built here: the
  incident-response CLI reads files.
- **Stage 3** is a stateless service: any number of replicas reading the resolutions store.
- **The contract is the risk.** Three projects, three copies of each record's schema. Version the
  records (the Flink results already carry `agent_version` and `prompt_version`; resolutions carry
  `workflow_version`), and keep tests that parse real samples, as these projects do.
