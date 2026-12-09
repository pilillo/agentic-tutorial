"""Lesson 8: time travel. Every checkpoint can be inspected, replayed or forked.

With a checkpointer, a thread keeps every intermediate state, not just the last one:
- `get_state_history(config)`: all checkpoints, newest first;
- `invoke(None, checkpoint_config)`: replay from that point;
- `update_state(checkpoint_config, values)`: write a *new* checkpoint branching from an old
  one (a fork). The original history stays: nothing is overwritten.

Use it to debug ("what did the graph know before it planned?") and to answer "what if":
here, what the plan would have been had the diagnosis been different.

Run:  uv run python -m lessons.l08_time_travel
"""

from langgraph.checkpoint.memory import InMemorySaver

from lessons.l06_checkpointers import build_graph
from lessons.ops import checkpoint_serde, load_incidents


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


if __name__ == "__main__":
    main()
