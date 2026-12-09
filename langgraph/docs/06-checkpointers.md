---
title: "Lesson 6: Checkpointers and threads"
description: "Kill the process mid-run, resume from SQLite, and see what each durability mode keeps."
order: 6
---

# Lesson 6: Checkpointers and threads

**Goal:** make a run survive the process that started it.
**File:** [`lessons/l06_checkpointers.py`](../lessons/l06_checkpointers.py), checkpointer in
[`lessons/ops.py`](../lessons/ops.py)

## The idea

This is what LangGraph adds over a plain agent library. Compile with a **checkpointer** and
run with a **thread id**: after every superstep the state is saved, along with which nodes come
next. Invoking the same thread with input `None` continues from the last checkpoint, and
finished nodes don't run again. A thread is one incident here; elsewhere, a conversation or a
job.

Checkpointers: `InMemorySaver` (tests), `SqliteSaver` (one machine), `PostgresSaver`
(production). They all keep every checkpoint, not only the last
([lesson 8](08-time-travel.md) uses that).

**When** checkpoints are written is the `durability` argument:

| mode | checkpoint written | a hard crash loses |
|---|---|---|
| `"sync"` | before the next step starts | the step that was running |
| `"async"` (default) | in the background, while the next step runs | possibly the last steps |
| `"exit"` | only when the run ends or pauses | the whole run |

## The code

The lesson starts a **worker process** that dies with `os._exit(1)` inside the third node (no
exception handler runs, like `kill -9` or the OOM killer), then resumes in a new process:

<!-- excerpt: ../lessons/l06_checkpointers.py#step,worker -->
```python
def step(name: str) -> None:
    print(f"   [pid {os.getpid()}] running {name}", flush=True)
    if os.getenv("CRASH_IN") == name:
        print(f"   [pid {os.getpid()}] killed inside {name}", flush=True)
        os._exit(1)  # no cleanup, no exception handlers: like a kill -9 or an OOM kill


def worker(thread_id: str, durability: str, resume: bool) -> None:
    incident = next(i for i in load_incidents() if i.incident_id == thread_id)
    config = {"configurable": {"thread_id": thread_id}}
    with open_checkpointer(DB) as checkpointer:
        graph = build_graph(checkpointer)
        start = None if resume else {"incident_id": thread_id, "service": incident.service, "message": incident.message}
        try:
            result = graph.invoke(start, config, durability=durability)  # None = continue the thread
        except EmptyInputError:
            print(f"   [pid {os.getpid()}] nothing saved for this thread: it must start again from the input")
            return
        print(f"   [pid {os.getpid()}] done: {result['remediation'].action} {result['remediation'].target}")
```

`open_checkpointer` opens a `SqliteSaver` with an explicit list of types it may load
back. More on that below.

## Run it

```text
durability='sync', thread INC-5bac1d21
1) first attempt, killed in 'plan'
   [pid 45073] running gather_context
   [pid 45073] running diagnose
   [pid 45073] running plan
   [pid 45073] killed inside plan
   worker exit code 1
   saved: 4 checkpoints, keys ['cause', 'context', 'incident_id', 'message', 'service'], next step ('plan',)
2) resume the thread (input None)
   [pid 45074] running plan
   [pid 45074] done: failover_db orders
   worker exit code 0

durability='async', thread INC-5bac1d21
1) first attempt, killed in 'plan'
   ...
   saved: 1 checkpoints, keys [], next step ('__start__',)
2) resume the thread (input None)
   [pid 45085] running gather_context
   [pid 45085] running diagnose
   [pid 45085] running plan
   [pid 45085] done: failover_db orders

durability='exit', thread INC-5bac1d21
1) first attempt, killed in 'plan'
   ...
   saved: 0 checkpoints, keys [], next step ()
2) resume the thread (input None)
   [pid 45087] nothing saved for this thread: it must start again from the input
```

With `"sync"`, only `plan` ran again. With the default `"async"`, the background writes
hadn't reached the database when the process died. In three runs, the thread kept one
checkpoint each time (twice before the input, once just the input), and every step reran.
With `"exit"`, nothing was saved.

## What can go wrong

- **The default doesn't survive a hard crash.** With `"async"`, a node that *raises* still
  leaves every checkpoint behind: in a check with the same graph, a `RuntimeError` in `plan` left
  4 checkpoints and `next=('plan',)`, as with `"sync"`. After `kill -9` the last steps are
  gone, as shown above. Use `"sync"` when steps are expensive or have side effects.
- **Resuming reruns the step that was running.** Exactly-once applies to *finished* steps. A
  step that did something before the crash does it again: [lesson 9](09-durable-side-effects.md).
- **Checkpoints are deserialized into objects.** If someone can write to your checkpoint
  database, the loader could be made to build arbitrary types. LangGraph 1.3 prints
  `Deserializing unregistered type lessons.ops.Incident from checkpoint. This will be blocked
  in a future version` for every type it wasn't told about. The fix is an allowlist:

<!-- excerpt: ../lessons/ops.py#checkpoint_serde,open_checkpointer -->
```python
def checkpoint_serde() -> JsonPlusSerializer:
    """Checkpoints are deserialized into Python objects, so whoever can write to the store
    could make the loader build arbitrary types. LangGraph 1.3 warns about types it was not
    told about, and will block them in a future version: this is the explicit allowlist."""
    return JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES)


@contextmanager
def open_checkpointer(path: Path | str):
    """A SQLite checkpointer that loads back only the types in CHECKPOINT_TYPES."""
    conn = sqlite3.connect(str(path), check_same_thread=False)
    try:
        yield SqliteSaver(conn, serde=checkpoint_serde())
    finally:
        conn.close()
```

  With `LANGGRAPH_STRICT_MSGPACK=true`, a type that isn't listed doesn't raise an error: it
  comes back as a plain `dict`, and the failure shows up later as an `AttributeError` far from
  the cause. A test in [test_lessons.py](../tests/test_lessons.py) pins that behaviour down.

## In the other frameworks

- **PydanticAI**: no checkpointer of its own. You store the message history yourself, or wrap
  the agent in a durable-execution engine (Temporal, DBOS, Prefect) with
  `pydantic_ai.durable_exec`.
- **Flink Agents** ([lesson 9](../../flink-agents/docs/09-durable-execution.md)): checkpoints
  are Flink's, taken for the whole job every N seconds together with the Kafka offsets. Nobody
  calls "resume": after a failure, the job restarts from the last checkpoint and replays the
  input. See [production page 1](../../docs/production/01-change-and-replay.md).

**Next:** [Lesson 7: Human in the loop](07-human-in-the-loop.md)
