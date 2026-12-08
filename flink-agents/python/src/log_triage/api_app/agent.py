"""Log-triage Workflow Agent defined with the direct Python API (Flink Agents 0.4.0).

Same graph as the YAML example; Resources and Actions are declared with decorators.
Resource names are the decorated method names.
"""

from flink_agents.api.agents.agent import Agent
from flink_agents.api.decorators import (
    action,
    chat_model_connection,
    chat_model_setup,
    prompt,
    tool,
)
from flink_agents.api.events.event import Event
from flink_agents.api.events.event_type import EventType
from flink_agents.api.prompts.prompt import Prompt
from flink_agents.api.resource import ResourceDescriptor, ResourceName
from flink_agents.api.runner_context import RunnerContext

# Mandatory Ollama setup argument (str): a model tag available on the Ollama server.
OLLAMA_MODEL = "TODO_REQUIRED_MODEL"

# TODO(user): write the triage instructions; {placeholders} must match prompt_args.
TRIAGE_PROMPT_TEXT = "TODO(user): triage prompt"


class LogTriageAgent(Agent):
    """Per-source log triage (alert vs noise) with a known-issue lookup Tool."""

    @chat_model_connection
    @staticmethod
    def chat_model_connection() -> ResourceDescriptor:
        """Python Ollama connection. Optional: base_url (default http://localhost:11434),
        request_timeout."""
        return ResourceDescriptor(clazz=ResourceName.ChatModel.OLLAMA_CONNECTION)

    @prompt
    @staticmethod
    def triage_prompt() -> Prompt:
        return Prompt.from_text(TRIAGE_PROMPT_TEXT)

    @chat_model_setup
    @staticmethod
    def chat_model() -> ResourceDescriptor:
        return ResourceDescriptor(
            clazz=ResourceName.ChatModel.OLLAMA_SETUP,
            connection="chat_model_connection",
            model=OLLAMA_MODEL,
            prompt="triage_prompt",
            tools=["lookup_known_issue"],
        )

    @tool
    @staticmethod
    def lookup_known_issue(request: str) -> str:
        """Look up known issues related to a log event.

        Parameters
        ----------
        request : str
            Description of the log event to look up.
        """
        # TODO(user): define the request/result contract, the backing store or
        # service, authentication, and the not-found / error behaviour.
        raise NotImplementedError("TODO(user): connect the known-issue lookup backend")

    @action(EventType.InputEvent)
    @staticmethod
    def triage_log(event: Event, ctx: RunnerContext) -> None:
        """Starts one run per LogRecord.

        ``event.input`` is a LogRecord; ``ctx.short_term_memory`` is keyed state for its
        ``source``. Start the chat/tool loop with
        ``ctx.send_event(ChatRequestEvent(model="chat_model", messages=[...], prompt_args={...}))``.

        TODO(user): per-source state (content, size, eviction), message/prompt_args
        construction, and malformed-record handling.
        """
        raise NotImplementedError(
            "TODO(user): update per-source state and send ChatRequestEvent(model='chat_model')"
        )

    @action(EventType.ChatResponseEvent)
    @staticmethod
    def emit_triage_result(event: Event, ctx: RunnerContext) -> None:
        """Ends the run. ``event.response.text`` holds the model's final answer; emit
        ``OutputEvent(output=...)`` to produce a result record.

        TODO(user): result shape, parsing, state write-back, and parse-failure handling.
        """
        raise NotImplementedError("TODO(user): parse the chat response and emit OutputEvent")
