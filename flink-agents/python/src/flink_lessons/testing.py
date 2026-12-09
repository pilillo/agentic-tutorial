"""A scripted chat model for offline runs (lesson 13). Selected with LESSON_MODEL=scripted.

To the runtime it is a chat model like Ollama: resources, events and the built-in chat action
all run, only the answer is canned. It lives in an importable module because the Python
embedded in the Flink JVM imports it by name.
"""

from typing import Any, Sequence

from flink_agents.api.chat_message import ChatMessage
from flink_agents.api.chat_models.chat_model import BaseChatModelSetup
from flink_agents.api.chat_result import ChatResult, TokenUsage


class ScriptedModel(BaseChatModelSetup):
    """Answers every request with a fixed sentence naming the first words it was asked."""

    def open(self) -> None:
        """Nothing to connect to."""

    @property
    def model_kwargs(self) -> dict[str, Any]:
        return {}

    def chat(self, messages: Sequence[ChatMessage], **kwargs: Any) -> ChatResult:
        prompt = messages[-1].text
        return ChatResult(
            message=ChatMessage.assistant(f"scripted answer to: {prompt[:60]}"),
            usage=TokenUsage(prompt_tokens=len(prompt.split()), completion_tokens=5),
        )
