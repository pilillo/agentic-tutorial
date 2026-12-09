"""Lesson 6: custom events and branching. The graph is which events trigger which actions.

An action can send any event, not only the built-in ones: `Event(type="...", attributes={...})`.
Actions subscribe with trigger conditions: an event type name, or a Boolean expression over
the event's `type` and attributes (CEL syntax), for example
`type == "Suspicious" && severity >= 3`. Several conditions on one action combine with OR.

Here one action routes each record by rules; the other actions handle each branch. No model:
the point is the wiring, and that routing by rules happens before any model is paid for.

Run:  uv run python -m flink_lessons.l06_events_and_branching
"""

from flink_agents.api.agents.agent import Agent
from flink_agents.api.decorators import action
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.runner_context import RunnerContext

from flink_lessons.common import records, run
from log_triage.triage_logic import looks_like_injection

SEVERITY = {"ERROR": 3, "WARN": 2, "INFO": 1}


class RoutingAgent(Agent):
    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def route(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input
        severity = next((n for level, n in SEVERITY.items() if record["message"].startswith(level)), 0)
        kind = "Suspicious" if looks_like_injection(record["message"]) else "Classified"
        ctx.send_event(Event(type=kind, attributes={"id": record["id"], "severity": severity}))

    @action('type == "Classified" && severity >= 3')
    @staticmethod
    def page(event: Event, ctx: RunnerContext) -> None:
        ctx.send_event(OutputEvent(output={"id": event.get_attr("id"), "branch": "page"}))

    @action('type == "Classified" && severity == 2')
    @staticmethod
    def ticket(event: Event, ctx: RunnerContext) -> None:
        ctx.send_event(OutputEvent(output={"id": event.get_attr("id"), "branch": "ticket"}))

    @action("Suspicious")  # a plain type name: every Suspicious event, whatever its severity
    @staticmethod
    def quarantine(event: Event, ctx: RunnerContext) -> None:
        ctx.send_event(OutputEvent(output={"id": event.get_attr("id"), "branch": "human review"}))

    # Classified events with severity 1 (INFO) match no action: the run simply ends, no output.


def main() -> None:
    for output in sorted(run(RoutingAgent(), records()), key=lambda o: o["id"]):
        print(output)


if __name__ == "__main__":
    from flink_lessons.l06_events_and_branching import main

    main()
