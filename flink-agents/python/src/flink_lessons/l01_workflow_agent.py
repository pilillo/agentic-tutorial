"""Lesson 1: a Workflow Agent is actions triggered by events. No model yet.

An agent is a class with *actions*: functions that run when an event of a given type
arrives, and send new events. Each stream record starts one *run* with an `InputEvent`;
the run ends when no events are left, and every `OutputEvent` it sent goes to the output
stream. Records are partitioned by key; runs for the same key never overlap.

Run:  uv run python -m flink_lessons.l01_workflow_agent
"""

from flink_agents.api.agents.agent import Agent
from flink_agents.api.decorators import action
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.runner_context import RunnerContext

from flink_lessons.common import records, run

LEVELS = ("ERROR", "WARN", "INFO")


class LevelAgent(Agent):
    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def classify(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input  # the stream element: here a dict
        level = next((lvl for lvl in LEVELS if record["message"].startswith(lvl)), "UNKNOWN")
        ctx.send_event(OutputEvent(output={"id": record["id"], "source": record["source"], "level": level}))


def main() -> None:
    for output in run(LevelAgent(), records()):
        print(output)


if __name__ == "__main__":
    # The JVM imports actions by module name; `__main__` isn't importable there, so run
    # main() from the module's real name (the "What can go wrong" section explains).
    from flink_lessons.l01_workflow_agent import main

    main()
