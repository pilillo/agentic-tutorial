---
title: "Lesson 8: Testing agents without an LLM"
description: "Unit-test agent logic deterministically with TestModel, FunctionModel and agent.override."
order: 8
---

# Lesson 8: Testing agents without an LLM

**Goal:** test your agent code fast, for free, and with the same result every time.
**File:** [`tests/test_agents.py`](../tests/test_agents.py)

## The idea

Your agent's *code* (tools, validators, routing, guardrails) should be tested like any code. Swap
the real model for a fake one:

| Tool | What it does | Use for |
|---|---|---|
| `TestModel` | calls every tool, then returns schema-valid placeholder data | smoke tests: does it run? |
| `FunctionModel(fn)` | your function decides each model response | exact scenarios: "call this tool, then answer" |
| `agent.override(model=...)` | swaps the model inside a `with` block | any test |
| `models.ALLOW_MODEL_REQUESTS = False` | fails if a real model is called | safety net |

## The code

A scripted "LLM" that calls `get_price`, then repeats the tool's answer:

```python
    def fake_llm(messages, info: AgentInfo) -> ModelResponse:
        # Turn 1: ask for the price. Turn 2: repeat what the tool returned.
        tool_returns = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not tool_returns:
            return ModelResponse(parts=[ToolCallPart("get_price", {"book_id": "dune"})])
        return ModelResponse(parts=[TextPart(tool_returns[-1].content)])
```

```python
    with shop_agent.override(model=FunctionModel(fake_llm)):
        result = shop_agent.run_sync("price of dune?", deps=deps)
    assert "6.25 EUR" in result.output  # 12.50 with a 50% discount
```

This tests the discount logic end to end through the real agent loop, without an LLM.

To test that a validator forces a retry, make the fake model wrong the first time:

```python
        quantity = 10 if len(calls) == 1 else 7  # first try is too many
```

## Run it

```bash
uv run pytest -v
```

The whole suite (24 tests across all lessons) runs in about two seconds.

## Tests vs evals

Tests check **your code** with a fake model: deterministic, run on every commit.
Evals ([lesson 16](16-evals.md)) check **the real model's behaviour**: statistical, run when you
change models or prompts. You need both.

## In the other frameworks

- **LangGraph** ([lesson 14](../../langgraph/docs/14-testing.md)): test nodes as functions, replace the model, and assert on checkpoints and interrupts.
- **Flink Agents** ([lesson 13](../../flink-agents/docs/13-testing.md)): unit-test actions with a fake context, and run the whole job offline with a scripted model.

**Next:** [Lesson 9: Extraction](09-extraction.md)
