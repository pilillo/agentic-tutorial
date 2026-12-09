"""Lesson 4: tools. Declared as resources, listed on the chat setup, run by a built-in action.

`@tool` turns a function (with a docstring describing its parameters) into a tool
resource. A chat setup lists the tools the model may call. When the model's answer asks for
tool calls, the built-in tool action runs them and sends the results back to the model;
your action only sees the final `ChatResponseEvent`. A tool that raises doesn't fail the
job: the model is told the tool failed and carries on.

Run:  uv run python -m flink_lessons.l04_tools
"""

from flink_agents.api.agents.agent import Agent
from flink_agents.api.chat_message import ChatMessage
from flink_agents.api.decorators import action, chat_model_setup, tool
from flink_agents.api.events.chat_event import ChatRequestEvent, ChatResponseEvent
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.resource import ResourceDescriptor
from flink_agents.api.runner_context import RunnerContext

from flink_lessons.common import PROJECT, chat_setup, model_name, records, run
from log_triage import backends


CALLS = PROJECT / "out" / "l04_tool_calls.log"


def log_call(line: str) -> None:
    """Tools run inside the Flink JVM: their print() doesn't reach this console, a file does."""
    CALLS.parent.mkdir(exist_ok=True)
    with CALLS.open("a") as handle:
        handle.write(line + "\n")


class ToolAgent(Agent):
    @chat_model_setup
    @staticmethod
    def investigator() -> ResourceDescriptor:
        return chat_setup(tools=["lookup_known_issue", "error_rate"])  # names of the tool resources

    @tool
    @staticmethod
    def lookup_known_issue(service: str, description: str) -> str:
        """Look up known issues for a service.

        Parameters
        ----------
        service : str
            The service that logged the line, e.g. payments-api.
        description : str
            A short description of the problem.
        """
        result = backends.lookup_known_issue(service, description)
        log_call(f"lookup_known_issue({service!r}, {description!r}) -> {result[:70]}")
        return result

    @tool
    @staticmethod
    def error_rate(service: str) -> str:
        """Current share of failing requests for a service.

        Parameters
        ----------
        service : str
            The service, e.g. orders.
        """
        log_call(f"error_rate({service!r}) -> raises ConnectionError")
        raise ConnectionError("metrics backend unreachable")  # a tool that always fails

    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def investigate(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input
        ctx.sensory_memory.set("record_id", record["id"])
        question = (
            f"Service {record['source']} logged: {record['message']}\n"
            "Check whether it is a known issue and how many requests are failing, "
            "then say in one sentence whether someone must act."
        )
        ctx.send_event(ChatRequestEvent(model="investigator", messages=[ChatMessage.user(question)]))

    @action(ChatResponseEvent.EVENT_TYPE)
    @staticmethod
    def report(event: Event, ctx: RunnerContext) -> None:
        response = ChatResponseEvent.from_event(event)
        text = str(response.error) if response.is_failed else response.response.text.strip()
        ctx.send_event(OutputEvent(output={"id": ctx.sensory_memory.get("record_id"), "answer": text}))


def main() -> None:
    print(f"model: {model_name()}")
    CALLS.unlink(missing_ok=True)
    chosen = [r for r in records() if r["id"] in ("r1", "r5")]
    for output in sorted(run(ToolAgent(), chosen), key=lambda o: o["id"]):
        print(output)
    print("tool calls:" if CALLS.exists() else "tool calls: none")
    for line in CALLS.read_text().splitlines() if CALLS.exists() else []:
        print(f"   {line}")


if __name__ == "__main__":
    from flink_lessons.l04_tools import main

    main()
