---
title: "Lesson 8: Time travel"
description: "Inspect every checkpoint of a thread, and fork from one to ask 'what if'."
order: 8
---

# Lesson 8: Time travel

**Goal:** debug a run by looking at what the graph knew at each step, and replay from any
point with a change.
**File:** [`lessons/l08_time_travel.py`](../lessons/l08_time_travel.py)

## The idea

A checkpointer keeps **every** checkpoint of a thread:

- `get_state_history(config)` lists them, newest first, each with the values and the next nodes;
- `invoke(None, checkpoint.config)` replays from that checkpoint;
- `update_state(checkpoint.config, values)` writes a new checkpoint that **branches** from it
  (a fork). Invoking the fork runs the rest of the graph on the changed state. The original
  branch stays in the history.

## The code

<!-- excerpt: ../lessons/l08_time_travel.py#main -->
```python
def main() -> None:
    graph = build_graph(InMemorySaver(serde=checkpoint_serde()))
    incident = load_incidents()[0]  # the OutOfMemoryError
    config = {"configurable": {"thread_id": incident.incident_id}}
    result = graph.invoke({"incident_id": incident.incident_id, "service": incident.service, "message": incident.message}, config)
    print(f"original run: cause={result['cause']} -> {result['remediation'].action}")

    print("\nhistory (newest first):")
    history = list(graph.get_state_history(config))
    for snapshot in history:
        print(f"   step {snapshot.metadata['step']:>2}  next={snapshot.next!s:<20} keys={sorted(snapshot.values)}")

    before_plan = next(s for s in history if s.next == ("plan",))
    print(f"\nfork from step {before_plan.metadata['step']} (before 'plan'), saying the cause was a dependency")
    fork_config = graph.update_state(before_plan.config, {"cause": "dependency_down"})
    forked = graph.invoke(None, fork_config)
    print(f"forked run:   cause={forked['cause']} -> {forked['remediation'].action}")

    print(f"\nthe thread now has {len(list(graph.get_state_history(config)))} checkpoints (it had {len(history)}): both branches are kept")
    latest = graph.get_state(config)
    print(f"the thread's latest state is the fork's: {latest.values['remediation'].action}")
```

## Run it

```text
   [pid 45848] running gather_context
   [pid 45848] running diagnose
   [pid 45848] running plan
original run: cause=bad_deploy -> rollback

history (newest first):
   step  3  next=()                   keys=['cause', 'context', 'incident_id', 'message', 'remediation', 'service']
   step  2  next=('plan',)            keys=['cause', 'context', 'incident_id', 'message', 'service']
   step  1  next=('diagnose',)        keys=['context', 'incident_id', 'message', 'service']
   step  0  next=('gather_context',)  keys=['incident_id', 'message', 'service']
   step -1  next=('__start__',)       keys=[]

fork from step 2 (before 'plan'), saying the cause was a dependency
   [pid 45848] running plan
forked run:   cause=dependency_down -> failover_db

the thread now has 7 checkpoints (it had 5): both branches are kept
the thread's latest state is the fork's: failover_db
```

Only `plan` ran for the fork: the steps before the fork point weren't repeated.

## What can go wrong

- **The latest state of the thread is now the fork.** Anyone reading the thread (an approval
  UI, a report) sees the "what if" as if it had happened. Fork into a copy when you're
  experimenting, or mark forks in the state.
- **Replaying a node that calls a model calls it again,** with a different answer possibly.
  Time travel replays your *code* on saved *state*, not the saved outputs of the nodes after
  the fork point.
- **History grows without limit.** Every superstep of every thread is a row. Production
  setups prune old checkpoints. Nothing does it for you.

## In the other frameworks

- **PydanticAI**: the message history is the only record. You can replay it into a new
  run, but nothing records intermediate states.
- **Flink Agents**: no per-run history. To "go back", restore a savepoint and replay the
  topic from an offset, which reprocesses everything after that point for every key
  ([production page 1](../../docs/production/01-change-and-replay.md)).

**Next:** [Lesson 9: Durable side effects](09-durable-side-effects.md)
