"""Log-triage Workflow Agent defined with the direct Python API (Flink Agents 0.4.0).

Same graph as the YAML example (yaml_app/agent.yaml): Resources are declared with
decorators, and resource names are the decorated method names. The Actions and the Tool
delegate to the shared implementations in ``log_triage.actions`` and
``log_triage.backends``.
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

from log_triage import actions, backends
from log_triage.config import setting
from log_triage.triage_logic import TRIAGE_PROMPT


class LogTriageAgent(Agent):
    """Per-source log triage (alert vs noise) with a known-issue lookup Tool."""

    @chat_model_connection
    @staticmethod
    def chat_model_connection() -> ResourceDescriptor:
        return ResourceDescriptor(
            clazz=ResourceName.ChatModel.OLLAMA_CONNECTION,
            base_url=setting("OLLAMA_BASE_URL"),
            request_timeout=float(setting("OLLAMA_REQUEST_TIMEOUT")),
        )

    @prompt
    @staticmethod
    def triage_prompt() -> Prompt:
        return Prompt.from_text(TRIAGE_PROMPT)

    @chat_model_setup
    @staticmethod
    def chat_model() -> ResourceDescriptor:
        return ResourceDescriptor(
            clazz=ResourceName.ChatModel.OLLAMA_SETUP,
            connection="chat_model_connection",
            model=setting("OLLAMA_MODEL"),
            temperature=0,
            think=setting("OLLAMA_THINK").lower() == "true",
            prompt="triage_prompt",
            tools=["lookup_known_issue"],
        )

    @tool
    @staticmethod
    def lookup_known_issue(source: str, description: str) -> str:
        """Look up known issues for a log source.

        Parameters
        ----------
        source : str
            The log record's source, e.g. payments-api.
        description : str
            A short description of the problem in the record.
        """
        return backends.lookup_known_issue(source, description)

    @action(EventType.InputEvent)
    @staticmethod
    def triage_log(event: Event, ctx: RunnerContext) -> None:
        actions.triage_log(event, ctx)

    @action(EventType.ChatResponseEvent)
    @staticmethod
    def emit_triage_result(event: Event, ctx: RunnerContext) -> None:
        actions.emit_triage_result(event, ctx)
