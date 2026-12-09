"""Lesson 3: structured output, and the second way to call a model: `await ctx.chat`.

`OutputSchema(output_schema=Model)` on a chat request asks the built-in chat action for an
object of that Pydantic type. Two styles:
- event style (lesson 2): send a ChatRequestEvent, read `ChatResponseEvent.structured_output`
  in another action;
- call style: an `async def` action awaits `ctx.chat(...)`. No second action, no sensory
  memory to carry the record across. The runtime still runs the call as events, and records
  it when durable execution is on.

Run:  uv run python -m flink_lessons.l03_structured_output
"""

from typing import Literal

from flink_agents.api.agents.agent import Agent
from flink_agents.api.agents.types import OutputSchema
from flink_agents.api.chat_message import ChatMessage
from flink_agents.api.decorators import action, chat_model_setup
from flink_agents.api.events.chat_event import ChatResponseError
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.resource import ResourceDescriptor
from flink_agents.api.runner_context import RunnerContext
from pydantic import BaseModel, ValidationError

from flink_lessons.common import chat_setup, model_name, records, run


class Severity(BaseModel):
    level: Literal["page", "ticket", "ignore"]
    reason: str


class SeverityAgent(Agent):
    @chat_model_setup
    @staticmethod
    def classifier() -> ResourceDescriptor:
        return chat_setup()

    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    async def classify(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input
        question = (
            f"Log line from {record['source']}: {record['message']}\n"
            "Should on-call be paged now, get a ticket, or ignore it? Answer in one sentence."
        )
        try:
            result = await ctx.chat("classifier", [ChatMessage.user(question)], output_schema=OutputSchema(output_schema=Severity))
        except ChatResponseError as error:  # the model call failed after its retries
            ctx.send_event(OutputEvent(output={"id": record["id"], "error": str(error)}))
            return
        try:
            severity = Severity.model_validate_json(result.text)
        except ValidationError:
            ctx.send_event(OutputEvent(output={"id": record["id"], "unparsed": result.text[:200]}))
            return
        ctx.send_event(OutputEvent(output={"id": record["id"], "level": severity.level, "reason": severity.reason}))


def main() -> None:
    print(f"model: {model_name()}")
    for output in sorted(run(SeverityAgent(), records()), key=lambda o: o["id"]):
        print(output)


if __name__ == "__main__":
    from flink_lessons.l03_structured_output import main

    main()
