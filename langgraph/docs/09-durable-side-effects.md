---
title: "Lesson 9: Durable side effects"
description: "The Functional API: finished tasks aren't rerun on resume, but an action still needs an idempotency key."
order: 9
---

# Lesson 9: Durable side effects

**Goal:** make sure a rollback happens once, even when the process dies at the worst moment.
**File:** [`lessons/l09_durable_side_effects.py`](../lessons/l09_durable_side_effects.py)

## The idea

The **Functional API** is LangGraph's other way to write a workflow: plain Python control
flow in an `@entrypoint`, calling `@task` functions. It uses the same checkpointer as a graph.
Each task's result is saved when it returns. When a crashed run is resumed, tasks that
finished return their saved result **without running**.

This protects a side effect only once its task has *returned*. If the process dies after the
effect but before the return (the HTTP call succeeded, then the pod was killed), the task
reruns on resume, and the action happens twice unless the action itself is **idempotent**.

## The code

<!-- excerpt: ../lessons/l09_durable_side_effects.py#execute,build -->
```python
@task
def execute(key: str, remediation: Remediation) -> dict:
    print(f"   [pid {os.getpid()}] task execute")
    if os.getenv("NAIVE"):  # no key: every call acts
        with actions_file().open("a") as handle:
            handle.write(json.dumps({"key": None, "action": remediation.action}) + "\n")
        print(f"   >>> EXECUTED {remediation.action} on {remediation.target} (no key)")
        done = {"repeated": False}
    else:
        done = execute_action(key, remediation)
    crash_if("inside_execute")
    return done


def build(checkpointer):
    @entrypoint(checkpointer=checkpointer)
    def respond(incident: Incident) -> str:
        remediation = plan(incident).result()
        done = execute(f"{incident.incident_id}:{remediation.action}", remediation).result()
        return notify(incident, done).result()

    return respond
```

The keyed action, the same idea as `open_incident` in the Flink job:

<!-- excerpt: ../lessons/ops.py#execute_action -->
```python
def execute_action(key: str, remediation: Remediation) -> dict:
    """Pretend to roll back / fail over. Idempotent: the same key never acts twice."""
    path = actions_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        existing = find_action(key)
        if existing is not None:
            return existing | {"repeated": True}
        record = {"key": key, "action": remediation.action, "target": remediation.target}
        handle.write(json.dumps(record) + "\n")
        print(f"   >>> EXECUTED {remediation.action} on {remediation.target} (key {key})")
        return record | {"repeated": False}
```

## Run it

```text
A) killed in a later task: the finished execute task is not rerun
   [pid 45974] task plan
   [pid 45974] task execute
   >>> EXECUTED rollback on orders (key INC-67985d22:rollback)
   [pid 45974] task notify
   [pid 45974] killed at notify
   attempt 1 exit code 1
   [pid 45975] task notify
   [pid 45975] result: INC-67985d22: done
   attempt 2 exit code 0
   actions recorded: 1

B) killed inside execute, after acting, naive action
   [pid 45976] task plan
   [pid 45976] task execute
   >>> EXECUTED rollback on orders (no key)
   [pid 45976] killed at inside_execute
   attempt 1 exit code 1
   [pid 45986] task execute
   >>> EXECUTED rollback on orders (no key)
   [pid 45986] task notify
   [pid 45986] result: INC-67985d22: done
   attempt 2 exit code 0
   actions recorded: 2

B) killed inside execute, after acting, keyed action
   [pid 45987] task plan
   [pid 45987] task execute
   >>> EXECUTED rollback on orders (key INC-67985d22:rollback)
   [pid 45987] killed at inside_execute
   attempt 1 exit code 1
   [pid 45997] task execute
   [pid 45997] task notify
   [pid 45997] result: INC-67985d22: already done
   attempt 2 exit code 0
   actions recorded: 1
```

In A, the resumed run went straight to `notify`: `plan` and `execute` returned their saved
results. In B, `execute` ran again in both cases. The naive action rolled back twice; the keyed
one found its key and did nothing.

## What can go wrong

- **Task results must be serializable** (they're checkpointed), and code between tasks in
  the entrypoint reruns on resume. Keep anything with an effect inside a task.
- **The key must name the action, not the attempt.** `incident:action` is stable across
  retries; a random id or a timestamp would make every retry look new.
- **The key check and the action must be atomic** with respect to each other, or two
  workers can both find "no key" and both act. Here a file lock does it. In production, a unique
  constraint, or the target system's own idempotency key (most payment and ticketing APIs
  accept one), does.

## In the other frameworks

- **Flink Agents** ([lesson 9](../../flink-agents/docs/09-durable-execution.md)):
  `ctx.durable_execute(fn, durable_id=..., reconciler=...)` records results in an action
  state store (Kafka). The **reconciler** answers the case this lesson handles with a key: after a
  crash, it asks the target system whether the call happened. Same problem, same shape of
  answer.
- **PydanticAI**: `pydantic_ai.durable_exec` runs agent steps as Temporal activities or DBOS
  steps, with the same guarantee and the same gap.

**Next:** [Lesson 10: Long-term memory](10-long-term-memory.md)
