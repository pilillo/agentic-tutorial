---
title: "Lesson 7: Memory"
description: "Sensory memory lives for one run; short-term memory is Flink keyed state, per key, checkpointed; long-term memory is Mem0 writing to a vector store, per job and key."
order: 7
---

# Lesson 7: Memory

**Goal:** see which memory lasts how long, and where it lives.
**Files:** [`l07_memory.py`](../python/src/flink_lessons/l07_memory.py) (sensory and short-term),
[`l07b_long_term_memory.py`](../python/src/flink_lessons/l07b_long_term_memory.py) (long-term)

## The idea

| Memory | Scope | Lives in |
|---|---|---|
| `ctx.sensory_memory` | one run (one input record) | the run; cleared when it ends |
| `ctx.short_term_memory` | one key, across runs | Flink keyed state (heap, RocksDB, ForSt), checkpointed with the job |
| `ctx.long_term_memory` | one job, one key, one memory set | an external vector store, written through Mem0 (a model call per write) |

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

## Long-term memory

`ctx.long_term_memory` exists only when the job's configuration names three resources of the
agent: a chat model setup, an embedding model setup and a vector store. Flink Agents then builds
a [Mem0](https://github.com/mem0ai/mem0) memory on them. The second file declares the three
resources (reusing [lesson 8](08-retrieval.md)'s Ollama embedder and Chroma) and one action:

<!-- excerpt: ../python/src/flink_lessons/l07b_long_term_memory.py#LongTermMemoryAgent.remember,configure -->
```python
@action(InputEvent.EVENT_TYPE)
@staticmethod
def remember(event: Event, ctx: RunnerContext) -> None:
    step = InputEvent.from_event(event).input
    started = time.time()
    try:
        facts = ctx.long_term_memory.get_memory_set("facts")  # per job, key and set name
        if step["op"] == "add":
            # A demo: in production, run memory writes through ctx.durable_execute_async (see lesson 9).
            ids = facts.add(step["text"])
            found = [item.value for item in facts.get(ids=ids)] if ids else []
        elif step["op"] == "search":
            found = [item.value for item in facts.search(step["text"], limit=3)]
        else:
            found = [item.value for item in facts.get(limit=20)]
        result = {"found": found}
    except Exception as error:  # noqa: BLE001  (shown in the output, not hidden)
        result = {"error": f"{type(error).__name__}: {error}"[:300]}
    ctx.send_event(
        OutputEvent(
            output={
                "id": step["id"],
                "key": step["key"],
                "op": step["op"],
                "job": getattr(ctx.long_term_memory, "job_id", None),
                "seconds": round(time.time() - started, 1),
                **result,
            }
        )
    )


def configure(job_identifier: str | None = None):
    def setup(agents_env) -> None:
        add_embedding_connection(agents_env)
        config = agents_env.get_config()
        config.set(LongTermMemoryOptions.Mem0.CHAT_MODEL_SETUP, "memory_model")
        config.set(LongTermMemoryOptions.Mem0.EMBEDDING_MODEL_SETUP, "embedder")
        config.set(LongTermMemoryOptions.Mem0.VECTOR_STORE, "memory_store")
        if job_identifier:
            config.set(AgentConfigOptions.JOB_IDENTIFIER, job_identifier)

    return setup
```

Two things the code doesn't show, read from the installed 0.4 package
(`flink_agents/runtime/memory/mem0/mem0_long_term_memory.py`):

- **Every Mem0 call is scoped** with `user_id` = the job identifier, `agent_id` = the record's
  key, and `run_id` = the memory set's name. A call with an empty key is refused.
- **`add()` is not an insert.** Mem0 asks the chat model to extract facts from the text and to
  compare them with similar facts already stored, then adds, updates or skips each one. Only then
  does it embed the facts and write them to the vector store.

The lesson runs four short jobs on one Chroma directory. Job 1 adds a fact under `orders`,
searches for it from `orders` and from `payments-api`, adds the same text again (what a replayed
record would do), and lists the set. Jobs 2–4 check what a new job sees, without and with
`job-identifier`. Then it prints what Chroma holds:

```text
model: qwen3:1.7b, embeddings: nomic-embed-text
=== job 1: one job, two keys
--- job finished: 5 inputs, 5 outputs, 64s
{'id': 'a1', 'key': 'orders', 'op': 'add', 'job': 'a15f587bee2d7359c1ca5c66e47247b7', 'seconds': 39.6, 'found': ['The orders service stores its data in postgres-primary; when it is down, fail over to postgres-replica']}
{'id': 'a2', 'key': 'orders', 'op': 'search', 'job': 'a15f587bee2d7359c1ca5c66e47247b7', 'seconds': 0.0, 'found': ['The orders service stores its data in postgres-primary; when it is down, fail over to postgres-replica']}
{'id': 'a3', 'key': 'payments-api', 'op': 'search', 'job': 'a15f587bee2d7359c1ca5c66e47247b7', 'seconds': 0.0, 'found': []}
{'id': 'a4', 'key': 'orders', 'op': 'add', 'job': 'a15f587bee2d7359c1ca5c66e47247b7', 'seconds': 12.2, 'found': []}
{'id': 'a5', 'key': 'orders', 'op': 'list', 'job': 'a15f587bee2d7359c1ca5c66e47247b7', 'seconds': 0.0, 'found': ['The orders service stores its data in postgres-primary; when it is down, fail over to postgres-replica']}
=== job 2: a new job, no job-identifier
--- job finished: 1 inputs, 1 outputs, 6s
{'id': 'b1', 'key': 'orders', 'op': 'list', 'job': '5ffc1b6911c30936188d3262b56e6af4', 'seconds': 0.0, 'found': []}
=== job 3: job-identifier=l07b
--- job finished: 1 inputs, 1 outputs, 15s
{'id': 'c1', 'key': 'orders', 'op': 'add', 'job': 'l07b', 'seconds': 10.4, 'found': ['The orders service stores its data in postgres-primary; when it is down, fail over to postgres-replica']}
=== job 4: another job, job-identifier=l07b
--- job finished: 1 inputs, 1 outputs, 5s
{'id': 'd1', 'key': 'orders', 'op': 'list', 'job': 'l07b', 'seconds': 0.0, 'found': ['The orders service stores its data in postgres-primary; when it is down, fail over to postgres-replica']}
--- the vector store: 2 entries in Chroma collection 'long_term_memory'
{'user_id': 'a15f587bee2d7359c1ca5c66e47247b7', 'agent_id': 'orders', 'run_id': 'facts'}  'The orders service stores its data in postgres-primary; when it is down, fail over to postgres-replica'
{'user_id': 'l07b', 'agent_id': 'orders', 'run_id': 'facts'}  'The orders service stores its data in postgres-primary; when it is down, fail over to postgres-replica'
```

What the run shows (a second run gave the same results, with different timings):

- **Long-term memory is per key, not shared.** `payments-api` found nothing that `orders` had
  stored (a3). Knowledge that every key should see belongs in a vector store read through
  retrieval ([lesson 8](08-retrieval.md)), not in long-term memory.
- **It is also per job.** By default the job identifier is Flink's job id, new at every
  submission: job 2 found nothing that job 1 stored, and job 1's entry is still in Chroma, now
  unreachable. With `job-identifier` set (`AgentConfigOptions.JOB_IDENTIFIER`), job 4 found
  what job 3 stored. A new submission starts with empty long-term memory unless `job-identifier` is fixed: set it in
  any deployment that uses long-term memory. (A savepoint upgrade through the Kubernetes Operator
  wasn't tested here.)
- **Every write is a model call.** Each add took seconds (40 s and 12 s here; 6 s and 15 s in
  the second run); a search, which only embeds the query, took 0.1 s or less. What was stored is
  the model's rewording of the input: here the same sentence without its final full stop.
- **The repeated add stored nothing.** For a4, the model judged the fact already known and Mem0
  returned no ids, in both runs. That is the model's decision, made at every write: another model,
  or another wording, could add a near-duplicate or overwrite a fact.

Mem0 writes to the vector store at once, outside Flink's state. If the job fails and rolls back
to a checkpoint, the records after it are processed again, and their `add` calls run again; the
rollback doesn't undo the writes. This lesson didn't crash the job, so the a4 step only shows what
such a repeat does: here, nothing new. The API's documentation (`MemorySet` in
`flink_agents/api/memory/long_term_memory.py`) expects memory operations to be run through
`durable_execute_async`, which records their result in the action state store so that a replay
after a completed checkpoint skips them ([lesson 9](09-durable-execution.md)).

## Where each kind of state lives

| Kind | Lives in | Checkpointed with the job? | On replay after a failure |
|---|---|---|---|
| Sensory memory | the run | no: cleared when the run ends | the replayed run starts empty |
| Short-term memory | keyed state in the state backend (heap, RocksDB, ForSt) | yes | restored to the checkpoint, then rebuilt by the replayed records |
| Long-term memory | Mem0 → an external vector store | no | not rolled back: replayed `add` calls run again unless they go through `durable_execute` |
| Action state store | a Kafka topic or a Fluss table, external | no: it is the record that a replay reads | completed calls are skipped and their stored results returned ([lesson 9](09-durable-execution.md)) |
| Checkpoints themselves | durable storage: a volume or an object store | they *are* the snapshot | the job restarts from the latest completed one |

The action state store is not memory: the agent never reads it. It records the results of
`durable_execute` calls so that a replay doesn't repeat them. [How Flink runs a job](00-flink-in-brief.md)
draws all five on one diagram.

## What can go wrong

- **Short-term memory grows forever** unless you cap it (the log-triage app keeps the last 20
  entries, `HISTORY_MAX_ENTRIES`) and set a TTL.
- **Changing what you store breaks old state.** After an upgrade from a savepoint, the new code
  reads what the old code wrote: version it, as `load_history()` does with `HISTORY_VERSION`
  ([production page 1](../../docs/production/01-change-and-replay.md)).
- **A new submission starts with empty long-term memory** unless `job-identifier` is fixed, and
  the old entries stay in the vector store: nothing deletes them.
- **A long-term write can take seconds**, because it is a model call, and in this lesson it runs
  synchronously inside the action, so the subtask waits for it.
- **A hot key is one worker's problem.** Everything for one key runs on one instance, one run at a
  time. A key with 100× the traffic of the others is a bottleneck no parallelism fixes.

## In the other frameworks

- **LangGraph**: per-thread state in the checkpointer ([lesson 6](../../langgraph/docs/06-checkpointers.md))
  and memory shared across threads in the Store ([lesson 10](../../langgraph/docs/10-long-term-memory.md)),
  both in a database you run. Flink Agents has no equivalent of the Store: its long-term memory
  is per key, so shared knowledge goes through retrieval ([lesson 8](08-retrieval.md)).
- **PydanticAI** ([lessons 13](../../pydantic-ai/docs/13-short-term-memory.md),
  [14](../../pydantic-ai/docs/14-long-term-memory.md)): the message history and whatever store you bring.

**Next:** [Lesson 8: Retrieval](08-retrieval.md)
