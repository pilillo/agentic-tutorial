---
title: "Lesson 9: Durable execution"
description: "Crash the job right after a side effect: without an action state store the ticket is opened twice, with Kafka once."
order: 9
---

# Lesson 9: Durable execution

**Goal:** make a side effect happen once, even when the job fails and replays.
**File:** [`l09_durable_execution.py`](../python/src/flink_lessons/l09_durable_execution.py)

## The idea

When a Flink job fails, it restarts from its **last checkpoint** and replays the input after it.
Actions that already ran run again. `ctx.durable_execute(func, *args, durable_id=...)` records
func's result in an **action state store** (Kafka or Fluss). On replay, the same call returns the
stored result **without calling func**. A `reconciler` handles the remaining case: the call
started but its result was never stored. It asks the target system what happened (the log-triage
app's `incident_reconciler`).

**Kafka or Fluss.** Both are backends of the same store, chosen with `actionStateStoreBackend`.
[Apache Fluss](https://fluss.apache.org/) is streaming table storage built for Flink; as the
action state store it keeps the recorded results in a table (`flussActionStateDatabase`,
`flussActionStateTable`, `flussActionStateTableBuckets` in `flink_agents/api/core_options.py`)
instead of a topic. Same role, same guarantee, including the limit below: it only helps after a
completed checkpoint. It is not memory: the agent never reads it. This lesson runs Kafka; Fluss
wasn't run here.

The lesson crashes the job once, on purpose, right after the ticket for r3 is opened, then lets
Flink restart it. It runs twice: without a store, and with Kafka.

## The code

<!-- excerpt: ../python/src/flink_lessons/l09_durable_execution.py#open_ticket,DurableAgent,with_kafka_store -->
```python
def open_ticket(record_id: str) -> str:
    """The side effect: pretend to call a ticketing API."""
    with TICKETS.open("a") as handle:
        handle.write(record_id + "\n")
    return f"TCK-{record_id}"


class DurableAgent(Agent):
    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def handle(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input
        ticket = ctx.durable_execute(open_ticket, record["id"], durable_id=f"ticket:{record['id']}")
        if record["id"] == "r3" and not CRASHED.exists():
            CRASHED.touch()
            raise RuntimeError("simulated crash: the ticket is open, the action isn't finished")
        ctx.send_event(OutputEvent(output={"id": record["id"], "ticket": ticket}))


def with_kafka_store(agents_env) -> None:
    config = agents_env.get_config()
    config.set(AgentConfigOptions.ACTION_STATE_STORE_BACKEND, "kafka")
    config.set(AgentConfigOptions.KAFKA_BOOTSTRAP_SERVERS, KAFKA)
    config.set(AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC, f"l09-action-state-{uuid.uuid4().hex[:6]}")
    config.set(AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC_NUM_PARTITIONS, 1)
    config.set(AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC_REPLICATION_FACTOR, 1)
```

The input is a folder Flink watches, with one record file written every 3 s, starting once
the job is up (`drip`). Between files the job is idle, so checkpoints complete, as they would on
a real Kafka topic.

## Run it

```bash
docker run -d --name lt-kafka -p 9092:9092 apache/kafka:3.9.0
uv run python -m flink_lessons.l09_durable_execution
```

```text
without an action state store
   outputs: ['r1', 'r2', 'r3', 'r4', 'r5', 'r6']
   open_ticket calls: {'r1': 1, 'r2': 1, 'r3': 2, 'r4': 1, 'r5': 1, 'r6': 1}
with the Kafka action state store
   outputs: ['r1', 'r2', 'r3', 'r4', 'r5', 'r6']
   open_ticket calls: {'r1': 1, 'r2': 1, 'r3': 1, 'r4': 1, 'r5': 1, 'r6': 1}
```

Both jobs restored from a checkpoint taken after r2 (the log says `Restoring job … from
Checkpoint 14`, then `Checkpoint 19`), so r1 and r2 weren't replayed. r3 was: without a store
it opened its ticket again; with the Kafka store the replay got the stored `TCK-r3`.

## What can go wrong

Getting here took five attempts, and each failure is one you can hit in production:

- **A crash before the first checkpoint replays everything, store or not.** With the records
  arriving at once, the crash came before any checkpoint completed. The job restarted from
  scratch (`No checkpoint found during restore`), and r1, r2 and r3 all opened their tickets
  again, *with* the Kafka store too. The store is only consulted when the job resumes from a
  checkpoint.
- **A Python `map` that sleeps holds back the checkpoint.** Pacing the input with a sleeping
  `map` delayed the checkpoint barrier behind the Python operator's bundle (checkpoint 1 took 8.7 s),
  so the crash again came first.
- **`execute_and_collect()` can't survive a restart without checkpointing** (`Job restarted`), and
  with checkpointing on, Flink's default restart strategy retries forever: a job that fails on
  every attempt hangs instead of failing.
- **Passing a pyflink `Configuration` broke the embedded Python.** With
  `StreamExecutionEnvironment.get_execution_environment(config)`, or `env.configure(config)`,
  every attempt failed with `No module named 'pemja'`. `env.enable_checkpointing(500)` works.
  So this lesson keeps Flink's default restart strategy instead of configuring one.

And the limits of the guarantee itself:

- **The action must be deterministic**: on replay it must make the same durable calls, in the
  same order, with the same ids.
- **Without a reconciler, a call that started but whose result wasn't stored runs again.** For
  calls that can't be repeated, give the target an idempotency key, as `open_incident` does.

## In the other frameworks

- **LangGraph** ([lesson 9](../../langgraph/docs/09-durable-side-effects.md)): `@task` results
  are checkpointed per thread; a crash inside a task reruns it, the same gap, closed the same way
  with a key.
- **PydanticAI**: `pydantic_ai.durable_exec` with Temporal, DBOS or Prefect.

**Next:** [Lesson 10: The agent inside a Flink job](10-datastream-and-windows.md)
