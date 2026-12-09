---
title: "Lesson 7: Memory"
description: "Sensory memory lives for one run; short-term memory is Flink keyed state, per key, checkpointed."
order: 7
---

# Lesson 7: Memory

**Goal:** see which memory lasts how long, and where it lives.
**File:** [`l07_memory.py`](../python/src/flink_lessons/l07_memory.py)

## The idea

| Memory | Scope | Lives in |
|---|---|---|
| `ctx.sensory_memory` | one run (one input record) | the run; cleared when it ends |
| `ctx.short_term_memory` | one key, across runs | Flink keyed state (heap, RocksDB, ForSt), checkpointed with the job |
| `ctx.long_term_memory` | across keys | a Mem0-style store with a vector index |

Short-term memory is why Flink Agents exists: each key (a service, a user, a device) has its own
memory, on the worker that owns the key, with no database round trip, restored after a failure
together with the input position ([the architecture guide](../../docs/architecture.md)). Values
must be plain types. A TTL can expire keys that go quiet: `configure()` in
[config.py](../python/src/log_triage/config.py) sets 7 days.

## The code

<!-- excerpt: ../python/src/flink_lessons/l07_memory.py#MemoryAgent -->
```python
class MemoryAgent(Agent):
    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def remember(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input
        sensory_before = ctx.sensory_memory.is_exist("seen")  # always False: a new run
        ctx.sensory_memory.set("seen", True)

        memory = ctx.short_term_memory
        count = (memory.get("count") or 0) + 1  # None the first time this key is seen
        previous = memory.get("last_message")
        memory.set("count", count)
        memory.set("last_message", record["message"][:40])
        ctx.send_event(
            OutputEvent(
                output={
                    "id": record["id"],
                    "key": record["source"],
                    "sensory_before": sensory_before,
                    "runs_for_key": count,
                    "previous": previous,
                }
            )
        )
```

The lesson sends every record twice (with a new id), keyed by service.

## Run it

```text
--- job finished: 12 inputs, 12 outputs, 8s
{'id': 'r1', 'key': 'payments-api', 'sensory_before': False, 'runs_for_key': 1, 'previous': None}
{'id': 'r2', 'key': 'search', 'sensory_before': False, 'runs_for_key': 1, 'previous': None}
{'id': 'r3', 'key': 'orders', 'sensory_before': False, 'runs_for_key': 1, 'previous': None}
{'id': 'r4', 'key': 'auth', 'sensory_before': False, 'runs_for_key': 1, 'previous': None}
{'id': 'r5', 'key': 'orders', 'sensory_before': False, 'runs_for_key': 2, 'previous': 'ERROR java.lang.OutOfMemoryError: Java h'}
{'id': 'r6', 'key': 'payments-api', 'sensory_before': False, 'runs_for_key': 2, 'previous': 'WARN card declined: psp gateway timeout '}
{'id': 'r1b', 'key': 'payments-api', 'sensory_before': False, 'runs_for_key': 3, 'previous': 'ERROR payment capture failed for order 5'}
{'id': 'r2b', 'key': 'search', 'sensory_before': False, 'runs_for_key': 2, 'previous': 'INFO index refresh completed in 412ms'}
{'id': 'r3b', 'key': 'orders', 'sensory_before': False, 'runs_for_key': 3, 'previous': 'ERROR connection refused to postgres-pri'}
{'id': 'r4b', 'key': 'auth', 'sensory_before': False, 'runs_for_key': 2, 'previous': 'WARN token expired for session 81f2 (jwt'}
{'id': 'r5b', 'key': 'orders', 'sensory_before': False, 'runs_for_key': 4, 'previous': 'ERROR java.lang.OutOfMemoryError: Java h'}
{'id': 'r6b', 'key': 'payments-api', 'sensory_before': False, 'runs_for_key': 4, 'previous': 'WARN card declined: psp gateway timeout '}
```

Each service counts its own runs and remembers its own previous line; sensory memory is empty at
the start of every run.

## What can go wrong

- **Short-term memory grows forever** unless you cap it (the log-triage app keeps the last 20
  entries, `HISTORY_MAX_ENTRIES`) and set a TTL.
- **Changing what you store breaks old state.** After an upgrade from a savepoint, the new code
  reads what the old code wrote: version it, as `load_history()` does with `HISTORY_VERSION`
  ([production page 1](../../docs/production/01-change-and-replay.md)).
- **A hot key is one worker's problem.** Everything for one key runs on one instance, one run at a
  time. A key with 100× the traffic of the others is a bottleneck no parallelism fixes.

## In the other frameworks

- **LangGraph**: per-thread state in the checkpointer ([lesson 6](../../langgraph/docs/06-checkpointers.md)),
  cross-thread memory in the Store ([lesson 10](../../langgraph/docs/10-long-term-memory.md)), both in a
  database you run.
- **PydanticAI** ([lessons 13](../../pydantic-ai/docs/13-short-term-memory.md),
  [14](../../pydantic-ai/docs/14-long-term-memory.md)): the message history and whatever store you bring.

**Next:** [Lesson 8: Retrieval](08-retrieval.md)
