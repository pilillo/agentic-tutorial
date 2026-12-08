"""Lesson 8 - Testing agents without calling a real LLM.

* `models.ALLOW_MODEL_REQUESTS = False` makes any accidental real call fail.
* `agent.override(model=...)` swaps the model just for the test.
* `TestModel` calls every tool and fabricates schema-valid output: a smoke test.
* `FunctionModel` lets you script exactly what the "LLM" does, step by step.

Run with:  uv run pytest -v
"""

from pydantic_ai import ModelResponse, TextPart, ToolCallPart, ToolReturnPart, models
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from lessons.common import INVENTORY
from lessons.l02_structured_output import BookRecommendation
from lessons.l02_structured_output import agent as rec_agent
from lessons.l04_dependencies import ShopDeps
from lessons.l04_dependencies import agent as shop_agent
from lessons.l05_retries_and_validation import Order
from lessons.l05_retries_and_validation import agent as order_agent

models.ALLOW_MODEL_REQUESTS = False


def test_structured_output_smoke():
    with rec_agent.override(model=TestModel()):
        result = rec_agent.run_sync("anything")
    assert isinstance(result.output, BookRecommendation)


def test_discount_is_applied():
    def fake_llm(messages, info: AgentInfo) -> ModelResponse:
        # Turn 1: ask for the price. Turn 2: repeat what the tool returned.
        tool_returns = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not tool_returns:
            return ModelResponse(parts=[ToolCallPart("get_price", {"book_id": "dune"})])
        return ModelResponse(parts=[TextPart(tool_returns[-1].content)])

    deps = ShopDeps(customer_name="Test", loyalty_discount=0.5, inventory=INVENTORY)
    with shop_agent.override(model=FunctionModel(fake_llm)):
        result = shop_agent.run_sync("price of dune?", deps=deps)
    assert "6.25 EUR" in result.output  # 12.50 with a 50% discount


def test_order_is_capped_to_stock_via_retry():
    calls = []

    def fake_llm(messages, info: AgentInfo) -> ModelResponse:
        calls.append(1)
        output_tool = info.output_tools[0].name
        quantity = 10 if len(calls) == 1 else 7  # first try is too many
        return ModelResponse(parts=[ToolCallPart(output_tool, {"book_id": "foundation", "quantity": quantity})])

    with order_agent.override(model=FunctionModel(fake_llm)):
        result = order_agent.run_sync("ten copies of Foundation")
    assert result.output == Order(book_id="foundation", quantity=7)
    assert len(calls) == 2  # the validator forced exactly one retry
