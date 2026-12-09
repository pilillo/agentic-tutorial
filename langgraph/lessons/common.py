"""Shared helpers for the LangGraph lessons.

Every lesson that calls a model picks it from the MODEL environment variable:

    MODEL=ollama:qwen3:1.7b               (default: local and free)
    MODEL=anthropic:claude-sonnet-5-5     (needs ANTHROPIC_API_KEY)
    MODEL=test                            (offline: TestChatModel below, no network)

`init_chat_model` turns "provider:model" into a LangChain chat model, so a lesson never
names a provider class.
"""

from __future__ import annotations

import json
import os
from typing import Any

from dotenv import load_dotenv
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool

load_dotenv()

DEFAULT_MODEL = "ollama:qwen3:1.7b"


def model_name() -> str:
    return os.getenv("MODEL", DEFAULT_MODEL)


def get_model() -> BaseChatModel:
    """The chat model for this run: a real one, or TestChatModel when MODEL=test."""
    name = model_name()
    if name == "test":
        return TestChatModel()
    from langchain.chat_models import init_chat_model

    if name.startswith("ollama:"):
        # temperature 0 for repeatable runs; reasoning=False skips qwen3's thinking step
        # (much faster on a CPU, like THINKING=off in the PydanticAI lessons).
        return init_chat_model(name, temperature=0, reasoning=os.getenv("THINKING") == "on")
    return init_chat_model(name, temperature=0)


# --- An offline model, in the spirit of PydanticAI's TestModel ----------------------------
#
# LangChain's fake chat models return scripted text but can't bind tools, so graphs that use
# tools or structured output couldn't run offline. TestChatModel can: it calls every bound
# tool once, then answers; asked for structured output, it returns placeholder data that
# passes the schema. Like TestModel, its answers mean nothing: it checks the plumbing.


def _placeholder(schema: dict, defs: dict) -> Any:
    if "$ref" in schema:
        return _placeholder(defs[schema["$ref"].split("/")[-1]], defs)
    if "enum" in schema:
        return schema["enum"][0]
    if "anyOf" in schema:
        return _placeholder(schema["anyOf"][0], defs)
    kind = schema.get("type")
    if kind == "object":
        props = schema.get("properties", {})
        return {k: _placeholder(v, defs) for k, v in props.items() if k in schema.get("required", props)}
    if kind == "array":
        return [_placeholder(schema.get("items", {"type": "string"}), defs)]
    if kind == "integer":
        return 0
    if kind == "number":
        return 0.0
    if kind == "boolean":
        return False
    if kind == "null":
        return None
    return "a"


class TestChatModel(BaseChatModel):
    tools: list[dict] = []
    tool_choice: str | None = None
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "test"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):  # type: ignore[override]
        converted = [convert_to_openai_tool(t)["function"] for t in tools]
        if isinstance(tool_choice, dict):
            tool_choice = tool_choice.get("function", {}).get("name")
        return self.model_copy(update={"tools": converted, "tool_choice": tool_choice})

    def _call_tool(self, spec: dict, index: int) -> dict:
        params = spec.get("parameters", {})
        args = _placeholder(params, params.get("$defs", {}))
        return {"name": spec["name"], "args": args, "id": f"call_{self.calls}_{index}", "type": "tool_call"}

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls += 1
        forced = [t for t in self.tools if t["name"] == self.tool_choice]
        if forced:  # structured output: one call to the schema "tool"
            message = AIMessage(content="", tool_calls=[self._call_tool(forced[0], 0)])
        elif self.tools and not isinstance(messages[-1], ToolMessage):
            message = AIMessage(content="", tool_calls=[self._call_tool(t, i) for i, t in enumerate(self.tools)])
        else:
            seen = [m.content for m in messages if isinstance(m, ToolMessage)]
            message = AIMessage(content=json.dumps(seen) if seen else "a")
        return ChatResult(generations=[ChatGeneration(message=message)])
