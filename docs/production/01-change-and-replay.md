# 1. Prompts, models and state change over time

An agent's behaviour comes from four things: the code, the prompt, the model and its memory. All
four change, often independently, and outputs from before and after a change end up mixed in the
same table or topic. This page covers how to tell them apart, how to reprocess history safely,
and how to keep memory readable across upgrades.

**Back to:** [Running agents in production](../production-concerns.md)

---

## What changes, and who changes it

| What | Who changes it | How you notice |
|---|---|---|
| Code (actions, tools, parsing) | you, through a deploy | your release history |
| Prompt | you, often outside the normal release process | only if you version it |
| Model | you, **or the provider**: aliases like `latest` move silently | only if you record the model in every output |
| Memory format | you, through a deploy | when old state fails to load, possibly weeks later |
| Tool behaviour | the team that owns the tool or API | changes in the agent's answers with no change on your side |

**Pin model versions.** Use a dated model id instead of an alias wherever the provider offers
one. A local Ollama tag like `qwen3:1.7b` can also point to new weights after `ollama pull`.

---

## Stamp every output

Store enough with each result to explain it later: which input, which code, which prompt, which
model, and what it cost.

| Field | Example | Why |
|---|---|---|
| input id | `api-1` + Kafka `log-records/3@18842` | find the input again; deduplicate |
| agent version | `log-triage@0.2.0` | which code produced it |
| prompt version | first 12 hex characters of the prompt text's SHA-256 | prompt changes are invisible otherwise |
| model | the model the provider reports in its response | catches silent alias moves |
| tokens | input and output tokens | cost per key and per version |
| produced at | processing time | separates a backfill from the live run |

**Flink Agents 0.4.** The `ChatResponseEvent` carries a `ChatResult` with the model name and token
usage. In the log-triage example, every output is built by one function, so no output can miss
the stamp:

<!-- excerpt: ../../flink-agents/python/src/log_triage/triage_logic.py#AGENT_VERSION,PROMPT_VERSION,result_record -->
```python
AGENT_VERSION = "log-triage@0.2.0"


PROMPT_VERSION = hashlib.sha256(TRIAGE_PROMPT.encode()).hexdigest()[:12]


def result_record(
    record: dict,
    verdict: Verdict,
    label: str,
    decided_by: str,
    model: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    incident_id: str | None = None,
) -> dict:
    return {
        "kind": "result",
        "record_id": record["id"],
        "source": record["source"],
        "event_time": record["ts"],
        "label": label,
        "model_label": verdict.label if decided_by == "model" else None,
        "overridden_by_rule": decided_by == "model" and label != verdict.label,
        "known_issue_id": verdict.known_issue_id,
        "known_issue_status": verdict.known_issue_status,
        "reason": verdict.reason[:300],
        "decided_by": decided_by,  # model | rule | budget
        "incident_id": incident_id,
        "agent_version": AGENT_VERSION,
        "prompt_version": PROMPT_VERSION,
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }
```

The result action fills in the model and tokens from the response, and the input action stores
what the result action needs (the record's id, source and time) in **sensory memory**, which is
cleared at the end of each run (see `emit_triage_result` in
[actions.py](../../flink-agents/python/src/log_triage/actions.py)). One output from a run on
Kubernetes, read from the `triage-results` topic:

```json
{
 "kind": "result",
 "record_id": "r1",
 "source": "payments-api",
 "event_time": "2026-12-08T09:00:00+00:00",
 "label": "alert",
 "model_label": "alert",
 "overridden_by_rule": false,
 "known_issue_id": "KI-101",
 "known_issue_status": "found",
 "reason": "This is a known issue with the payments-api source where a PSP gateway timeout is reported. The provider has acknowledged the issue and it is being tracked.",
 "decided_by": "model",
 "incident_id": null,
 "agent_version": "log-triage@0.2.0",
 "prompt_version": "55caabb8e7db",
 "model": "qwen3:1.7b",
 "input_tokens": 103,
 "output_tokens": 67
}
```

**PydanticAI.** `result.output` is the typed answer, `result.response.model_name` the model and
`result.usage` the tokens. From the PydanticAI project (`MODEL=test uv run python -m
lessons.production` runs it offline):

<!-- excerpt: ../../pydantic-ai-tutorial/lessons/production.py#PROMPT_VERSION,stamped_triage -->
```python
PROMPT_VERSION = hashlib.sha256(INSTRUCTIONS.encode()).hexdigest()[:12]


async def stamped_triage(message: str) -> dict:
    """The answer, plus what produced it: store this, not just the answer."""
    result = await triage_agent.run(message)
    return {
        "triage": result.output.model_dump(),
        "prompt_version": PROMPT_VERSION,
        "model": result.response.model_name,
        "input_tokens": result.usage.input_tokens,
        "output_tokens": result.usage.output_tokens,
    }
```

---

## Rolling out a change

| | Stream agent (Flink) | Service agent (PydanticAI) |
|---|---|---|
| **Try it without risk** | run the new version as a **second job** on the same input topic, with its own consumer group, writing to its own output topic (shadow mode, [page 6](06-evals.md)) | call both versions for a sample of requests, return only the old one |
| **Switch** | consumers of the results move to the new topic, or the new version replaces the old job from a savepoint | a feature flag or a percentage rollout |
| **Roll back** | restart the old version from a savepoint taken **before** the upgrade; its memory hasn't seen the new version's writes | flip the flag back |

A savepoint taken before an upgrade is your undo button for memory. Keep it until the new
version has run long enough to trust.

---

## Replay and backfill

A stream can be reprocessed: start a job from an earlier offset or timestamp, and every event
since then flows through the agent again. You'd do this to fix a bug, apply a better prompt to
last week's data, or fill a new output for old events.

For agents, a replay is not the cheap, reproducible operation it is for ordinary stream jobs.

**It costs money.** Estimate before you start:

```
events in the period × fraction that reaches the model × model calls per event × tokens per call
```

Example (illustrative): 7 days × 2,000 events/s is 1.2 billion events. With 1 in 500 reaching
the model, 2 calls each and 2,000 tokens per call, that's about 9.7 billion tokens. Filtering
better before the agent is usually the cheapest fix for a replay, too.

**Results won't match.** The same prompt and model can give a different answer on the second
run. Temperature 0 makes this less likely, but providers don't guarantee identical outputs. So:

- Write a backfill to a **new topic or table**, never over results that people or systems have
  already acted on.
- Compare old and new outputs on a sample before replacing anything ([page 6](06-evals.md)).

**Side effects run again.** A replayed event calls tools again. During a backfill, disable tools
that notify, open tickets or change records, or point them at a dry-run implementation. Make them
idempotent anyway ([page 3](03-failures-and-backpressure.md)).

**Memory is rebuilt by the replay.** Short-term memory after a backfill reflects the replayed
events, processed by the new version. If the job starts from scratch rather than from a
savepoint, memory starts empty: the first events for each key are triaged without history.
Start the replay early enough that memory is warm by the period you care about.

**Recovery is not a backfill.** When Flink recovers from a failure, Flink Agents' durable
execution returns the **stored** results of model and tool calls that had completed, instead of
calling again. That needs an action state store (`actionStateStoreBackend`: Kafka or Fluss). A
deliberate backfill is a new run: it calls the model for every event.

---

## Memory has a schema

Short-term memory written by version 1 is read by version 2, possibly months later.

### Flink Agents

Flink Agents 0.4 only accepts memory values made of `None`, `bool`, `int`, `float`, `str`,
`bytes`, `list` and `dict` with string keys. Anything else is rejected with a `TypeError`. This
protects you from the worst case (pickled Python objects that can't be restored), but the
*meaning* of the data can still change: a renamed field, a list that becomes a summary.

Put a version in what you store, and upgrade it when you read. The example's per-source history
is at version 2; version 1 stored a plain list of labels:

<!-- excerpt: ../../flink-agents/python/src/log_triage/triage_logic.py#HISTORY_VERSION,HISTORY_MAX_ENTRIES,load_history,remember -->
```python
HISTORY_VERSION = 2


HISTORY_MAX_ENTRIES = 20


def load_history(stored: Any) -> dict:
    """Read the stored history, upgrading older formats.

    v1 (an earlier release of this example) stored a plain list of labels.
    v2 stores entries with event time, label and known issue id.
    """
    if stored is None:
        return {"v": HISTORY_VERSION, "recent": []}
    if isinstance(stored, list):  # v1
        return {"v": HISTORY_VERSION, "recent": [{"ts": None, "label": label, "issue": None} for label in stored]}
    if stored.get("v") == HISTORY_VERSION:
        return stored
    raise ValueError(f"unknown history version: {stored.get('v')!r}")


def remember(history: dict, ts: str | None, label: str, issue: str | None) -> dict:
    """Append a derived fact (never raw record text) and keep the last N entries."""
    entry = {"ts": event_time(ts).isoformat(), "label": label, "issue": issue}
    recent = (history["recent"] + [entry])[-HISTORY_MAX_ENTRIES:]
    return {"v": HISTORY_VERSION, "recent": recent}
```

Readers must accept the previous version for as long as state written by it can exist. A TTL
puts a limit on that.

**TTL** (Flink Agents 0.3+), set on the agents environment together with the other execution
options of the example:

<!-- excerpt: ../../flink-agents/python/src/log_triage/config.py#configure -->
```python
def configure(agents_env) -> None:
    """Agent execution options from docs/production (pages 1, 3)."""
    config = agents_env.get_config()
    # Bound concurrent model calls so a local Ollama server isn't overwhelmed.
    config.set(AgentExecutionOptions.NUM_ASYNC_THREADS, 2)
    # Retry failed model calls: waits 1 s, then 2 s. The default is no retry.
    config.set(AgentExecutionOptions.MAX_RETRIES, 2)
    config.set(AgentExecutionOptions.RETRY_WAIT_INTERVAL, 1)
    # Short-term memory expires 7 days after a source was last seen.
    config.set(AgentExecutionOptions.SHORT_TERM_MEMORY_STATE_TTL_MS, 7 * 24 * 3600 * 1000)
    config.set(
        AgentExecutionOptions.SHORT_TERM_MEMORY_STATE_TTL_UPDATE_TYPE,
        ShortTermMemoryTtlUpdate.ON_READ_AND_WRITE,
    )

    # Action state store: where durable execution records completed model and tool calls,
    # so a recovery returns their stored results instead of calling again (pages 1, 3).
    # Without one there is nothing to replay from. Enabled on the Kubernetes deployments.
    bootstrap = os.environ.get("ACTION_STATE_KAFKA_BOOTSTRAP")
    if bootstrap:
        config.set(AgentConfigOptions.ACTION_STATE_STORE_BACKEND, "kafka")
        config.set(AgentConfigOptions.KAFKA_BOOTSTRAP_SERVERS, bootstrap)
        config.set(AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC, os.environ["ACTION_STATE_TOPIC"])
        config.set(AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC_NUM_PARTITIONS, 1)
```

With `ON_READ_AND_WRITE`, a key's memory expires 7 days after it was last used. With
`ON_CREATE_AND_WRITE`, reads don't extend it.

**Upgrading the job.** Memory moves from one version to the next only through a savepoint or
checkpoint:

1. Stop the job with a savepoint. With the Flink Kubernetes Operator, set
   `upgradeMode: savepoint` (or `last-state`) on the `FlinkDeployment`, as this repository's
   [manifests](../../flink-agents/deploy/k8s/manifests/flink-python-api.yaml) do.
   `upgradeMode: stateless` **discards all memory on every upgrade**.
2. Deploy the new version, restoring from that savepoint.
3. Check that memory survived: a key that had history before should still have it.

Changes to the agent graph (adding or renaming actions) can change how the job's operators are
laid out. Rehearse each upgrade on a test cluster with a copy of a production savepoint before
running it in production.

### Stateless services

Stored conversation histories have the same problem. PydanticAI serialises them with
`ModelMessagesTypeAdapter`, and its format is designed to stay loadable across library versions.
The fields you store **around** the history (user preferences, extracted facts, summaries) are
yours: give them a version column and migrate them like any other table.

---

## Checklist

- [ ] Model versions pinned; the reported model is stored with every output
- [ ] Prompt version (hash) and agent version stored with every output
- [ ] A procedure for backfills: cost estimate, new output topic, side effects disabled, comparison
- [ ] Memory values carry a version; readers accept the previous one
- [ ] TTL on short-term memory
- [ ] Upgrades go through savepoints (`upgradeMode: savepoint` or `last-state`), rehearsed on a copy
- [ ] A savepoint from before each upgrade is kept until the new version is trusted
