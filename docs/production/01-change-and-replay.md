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
| agent version | `log-triage@1.4.0` | which code produced it |
| prompt version | first 12 hex characters of the prompt text's SHA-256 | prompt changes are invisible otherwise |
| model | the model the provider reports in its response | catches silent alias moves |
| tokens | input and output tokens | cost per key and per version |
| produced at | processing time | separates a backfill from the live run |

**Flink Agents 0.4.** The `ChatResponseEvent` carries a `ChatResult` with the model name and token
usage. A sketch of the result action:

```python
import hashlib

from flink_agents.api.events.chat_event import ChatResponseEvent
from flink_agents.api.events.event import Event, OutputEvent
from flink_agents.api.runner_context import RunnerContext

AGENT_VERSION = "log-triage@1.4.0"
TRIAGE_PROMPT_TEXT = "..."  # the prompt the agent uses
PROMPT_VERSION = hashlib.sha256(TRIAGE_PROMPT_TEXT.encode()).hexdigest()[:12]


def emit_triage_result(event: Event, ctx: RunnerContext) -> None:
    response = ChatResponseEvent.from_event(event)
    if response.is_failed:
        ...  # see page 3: send to a dead-letter output instead of raising
        return
    result = response.response
    usage = result.usage
    ctx.send_event(OutputEvent(output={
        "source": ctx.sensory_memory.get("source"),  # stored by the input action
        "verdict": result.text,                       # parse and validate this; see page 2
        "agent_version": AGENT_VERSION,
        "prompt_version": PROMPT_VERSION,
        "model": result.model,
        "input_tokens": usage.prompt_tokens if usage else None,
        "output_tokens": usage.completion_tokens if usage else None,
    }))
```

The input action stores what the result action needs (the source, the record's id) in **sensory
memory**, which is cleared at the end of each run.

**PydanticAI.** `result.output` is the typed answer, `result.response.model_name` the model and
`result.usage` the tokens:

```python
result = await triage_agent.run(prompt)
record = {
    "verdict": result.output.model_dump(),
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

Put a version in what you store, and upgrade it when you read:

```python
HISTORY_VERSION = 2


def load_history(ctx) -> dict:
    stored = ctx.short_term_memory.get("history")
    if stored is None:
        return {"v": HISTORY_VERSION, "recent": [], "summary": ""}
    if stored.get("v", 1) == 1:  # v1 kept only a list of messages
        return {"v": HISTORY_VERSION, "recent": stored["messages"][-10:], "summary": ""}
    return stored


def save_history(ctx, history: dict) -> None:
    ctx.short_term_memory.set("history", history)
```

Readers must accept the previous version for as long as state written by it can exist. A TTL
puts a limit on that.

**TTL** (Flink Agents 0.3+), set on the agents environment:

```python
from flink_agents.api.core_options import AgentExecutionOptions, ShortTermMemoryTtlUpdate

config = agents_env.get_config()
config.set(AgentExecutionOptions.SHORT_TERM_MEMORY_STATE_TTL_MS, 7 * 24 * 3600 * 1000)
config.set(AgentExecutionOptions.SHORT_TERM_MEMORY_STATE_TTL_UPDATE_TYPE,
           ShortTermMemoryTtlUpdate.ON_READ_AND_WRITE)
```

With `ON_READ_AND_WRITE`, a key's memory expires 7 days after it was last used. With
`ON_CREATE_AND_WRITE`, reads don't extend it.

**Upgrading the job.** Memory moves from one version to the next only through a savepoint or
checkpoint:

1. Stop the job with a savepoint. With the Flink Kubernetes Operator, set
   `upgradeMode: savepoint` (or `last-state`) on the `FlinkDeployment`. This repository's
   manifests use `upgradeMode: stateless`, which **discards all memory on every upgrade**.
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
