---
title: "Lesson 13: Streaming"
description: "Watch a run as it happens: node updates, custom progress events, and LLM tokens."
order: 13
---

# Lesson 13: Streaming

**Goal:** show progress and tokens while a run is in progress, not only its result.
**File:** [`lessons/l13_streaming.py`](../lessons/l13_streaming.py)

## The idea

`graph.stream(input, stream_mode=...)` yields as the run goes:

| mode | yields |
|---|---|
| `"values"` | the whole state after each step |
| `"updates"` | what each node returned, when it finishes |
| `"messages"` | LLM tokens as they're generated, from any model call in any node, with the node's name |
| `"custom"` | whatever a node sends with `get_stream_writer()` |

Pass a list of modes to get `(mode, data)` pairs. The `"messages"` mode works even though the
node calls `model.invoke()` and not a streaming method: LangGraph hooks the model's callbacks.

## The code

<!-- excerpt: ../lessons/l13_streaming.py#gather_context -->
```python
def gather_context(state: State) -> dict:
    write = get_stream_writer()
    service = state["incident"].service
    parts = []
    for name, lookup in (("deploys", ops.recent_deploys), ("errors", ops.error_rate), ("database", ops.db_status)):
        write({"progress": f"checking {name}"})
        parts.append(f"{name}: {lookup(service)}")
    return {"context": "\n".join(parts)}
```

```python
for mode, data in graph.stream({"incident": incident}, stream_mode=["updates", "custom", "messages"]):
```

## Run it

```text
model: ollama:qwen3:1.7b
[custom]   checking deploys
[custom]   checking errors
[custom]   checking database

[updates]  gather_context finished, wrote ['context']
[messages] from node 'explain': 1. The PostgreSQL primary instance is unreachable, causing service failures.  
2. The OrderExporter batch size was increased from 1k to 50k in the latest deployment.  
3. Three retries failed, and 31% of requests are failing, impacting service availability.
[updates]  explain finished, wrote ['explanation']


first token after 1.7s, 60 chunks, done after 4.7s
```

The reader sees text after 1.7 s instead of 4.7 s. Sentence 2 is irrelevant to this
incident: the model mentions every fact it was given.

## What can go wrong

- **Streaming structured output** gives you partial JSON in `"messages"`. Stream the
  human-facing text, and validate structured objects once they're complete.
- **Tokens from every model call are streamed**, including internal ones (a classifier, a
  judge). Filter on `metadata["langgraph_node"]` so users only see the node that talks to them.

## In the other frameworks

- **PydanticAI** ([lesson 6](../../pydantic-ai/docs/06-chat-and-streaming.md)):
  `agent.run_stream()` and `stream_text()`, plus streaming of partial structured output,
  validated as it grows.
- **Flink Agents**: no token streaming. The output of a run is an event on the output stream,
  emitted when the run ends. Progress is visible in metrics and the trace log
  ([lesson 12](../../flink-agents/docs/12-observability.md)).

**Next:** [Lesson 14: Testing](14-testing.md)
