"""Lesson 2: chat model resources, prompts, and the request/response events.

A model is two resources: a *connection* (where the server is: declared once in common.py
as "ollama") and a *setup* (which model, which options, which tools). A prompt is a third
resource, a template. Actions never call the model: they send a `ChatRequestEvent`; the
built-in chat action calls the model and sends back a `ChatResponseEvent`, which triggers
the next action. Data that the second action needs travels in sensory memory (one run).

Run:  uv run python -m flink_lessons.l02_chat_models_and_prompts
"""

from flink_agents.api.agents.agent import Agent
from flink_agents.api.chat_message import ChatMessage
from flink_agents.api.decorators import action, chat_model_setup, prompt
from flink_agents.api.events.chat_event import ChatRequestEvent, ChatResponseEvent
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.prompts.prompt import Prompt
from flink_agents.api.resource import ResourceDescriptor, ResourceType
from flink_agents.api.runner_context import RunnerContext

from flink_lessons.common import chat_setup, model_name, records, run


class ExplainAgent(Agent):
    @chat_model_setup
    @staticmethod
    def explainer() -> ResourceDescriptor:
        # = ResourceDescriptor(clazz=ResourceName.ChatModel.OLLAMA_SETUP, connection="ollama",
        #   model=..., temperature=0, think=False), or the scripted model offline (lesson 13)
        return chat_setup()

    @prompt
    @staticmethod
    def explain_prompt() -> Prompt:
        return Prompt.from_text(
            "You explain log lines to an on-call engineer. Service: {source}. "
            "Log line: {message}. Say in one short sentence what happened."
        )

    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def ask(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input
        ctx.sensory_memory.set("record_id", record["id"])  # read back in `answer`
        template = ctx.get_resource("explain_prompt", ResourceType.PROMPT)
        text = template.format_string(source=record["source"], message=record["message"])
        ctx.send_event(ChatRequestEvent(model="explainer", messages=[ChatMessage.user(text)]))

    @action(ChatResponseEvent.EVENT_TYPE)
    @staticmethod
    def answer(event: Event, ctx: RunnerContext) -> None:
        response = ChatResponseEvent.from_event(event)
        record_id = ctx.sensory_memory.get("record_id")
        if response.is_failed:
            ctx.send_event(OutputEvent(output={"id": record_id, "error": str(response.error)}))
            return
        result = response.response
        usage = result.usage
        ctx.send_event(
            OutputEvent(
                output={
                    "id": record_id,
                    "explanation": result.text.strip(),
                    "tokens": f"{usage.prompt_tokens}+{usage.completion_tokens}" if usage else None,
                }
            )
        )


def main() -> None:
    print(f"model: {model_name()}")
    for output in sorted(run(ExplainAgent(), records()), key=lambda o: o["id"]):
        print(output)


if __name__ == "__main__":
    from flink_lessons.l02_chat_models_and_prompts import main

    main()
