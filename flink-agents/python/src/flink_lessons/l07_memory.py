"""Lesson 7: memory. Sensory memory lives for one run; short-term memory lives per key.

- `ctx.sensory_memory`: scratch space for one run (one input record), shared by its
  actions, cleared when the run ends.
- `ctx.short_term_memory`: Flink keyed state. Every run of the same key (here: the same
  service) sees what earlier runs wrote, and it is checkpointed with the job. Values must be
  plain types: str, int, float, bool, None, and lists/dicts of them.
- `ctx.long_term_memory`: Mem0 writing to an external vector store, per job, key and memory
  set (lesson 7b, l07b_long_term_memory.py).

Short-term state can expire: `config.configure()` (used by the log-triage apps) sets a TTL.

Run:  uv run python -m flink_lessons.l07_memory
"""

from flink_agents.api.agents.agent import Agent
from flink_agents.api.decorators import action
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.runner_context import RunnerContext

from flink_lessons.common import records, run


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


def main() -> None:
    twice = records() + [r | {"id": r["id"] + "b"} for r in records()]  # each record again, new id
    for output in run(MemoryAgent(), twice):
        print(output)


if __name__ == "__main__":
    from flink_lessons.l07_memory import main

    main()
