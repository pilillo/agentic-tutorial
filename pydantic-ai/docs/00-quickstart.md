---
title: "PydanticAI in 5 minutes"
description: "Install PydanticAI, pick a model, and build an agent that returns typed data and calls your code."
order: 0.5
---

# PydanticAI in 5 minutes

PydanticAI is a Python framework for building LLM agents. You declare what the agent knows
(instructions), what it can do (tools) and what it must return (a Pydantic model). The
framework then runs the conversation with the model, calls your tools, validates the result,
and asks the model to fix its answer when it's invalid.

## 1. Install

```bash
uv init my-agent && cd my-agent
uv add pydantic-ai          # all providers; or e.g. 'pydantic-ai-slim[anthropic]' for just one
```

## 2. Pick a model

Models are strings of the form `provider:model`. Pick one:

| Option | Setup | Model string |
|---|---|---|
| Anthropic | `export ANTHROPIC_API_KEY=...` | `anthropic:claude-sonnet-5-5` |
| OpenAI | `export OPENAI_API_KEY=...` | `openai:gpt-5` |
| Local, free | install [Ollama](https://ollama.com), `ollama pull qwen3:1.7b`, `export OLLAMA_BASE_URL=http://localhost:11434/v1` | `ollama:qwen3:1.7b` |
| No model at all | nothing | `test` (fake answers, for wiring and tests) |

## 3. Your first agent

```python
from pydantic_ai import Agent

agent = Agent("anthropic:claude-sonnet-5-5", instructions="You are a concise bookshop assistant.")
result = agent.run_sync("Recommend one science-fiction classic.")
print(result.output)
```

`run_sync` sends the prompt and returns a result; `result.output` is the answer. In async
code use `await agent.run(...)`.

## 4. Get typed data back

Pass a Pydantic model as `output_type`. You get a validated object instead of text:

```python
from pydantic import BaseModel
from pydantic_ai import Agent

class Book(BaseModel):
    title: str
    author: str
    year: int

agent = Agent("anthropic:claude-sonnet-5-5", output_type=Book)
book = agent.run_sync("The most famous novel by Frank Herbert").output
print(book.title, book.year)  # a real Book instance, fields typed
```

If the model returns something that doesn't validate, PydanticAI sends it the validation
error and asks it to try again.

## 5. Let it call your code

Decorate a function and the model can call it. The type hints become the tool's schema and the
docstring becomes its description:

```python
from pydantic_ai import Agent

agent = Agent("anthropic:claude-sonnet-5-5", instructions="Check stock with the tool; never guess.")

@agent.tool_plain
def stock(title: str) -> int:
    """Return how many copies of a book are in stock."""
    return {"dune": 4, "foundation": 7}.get(title.lower(), 0)

print(agent.run_sync("Do you have Dune?").output)
```

The model decides to call `stock("Dune")`, reads the `4`, and answers in words. That loop
(model, tool, model, answer) is what makes it an *agent*.

## Choosing a local model

Small models differ a lot at calling tools, even at the same size. On a laptop CPU:

| Model | Size | Tool calls | Notes |
|---|---|---|---|
| `qwen3:1.7b` | 1.4 GB | reliable | 20–70 s per agent answer with thinking; 2–4 s without |
| `qwen2.5-coder:1.5b-instruct` | 1 GB | never worked in our tests | fine for structured output (step 4) |

Measurements are in [lesson 3](03-tools.md#what-can-go-wrong). Two tips:

- Models that can't call tools can often still return structured data. Wrap the type:
  `output_type=NativeOutput(Book)` (import it from `pydantic_ai`). Ollama then constrains the
  output to your schema. That also rules out tool calls in the same run, so use it for agents
  without tools ([lesson 17](17-oncall.md) shows what happens otherwise).
- Qwen3 "thinks" before answering. To turn that off with Ollama, pass
  `model_settings={"openai_reasoning_effort": "none"}`: much faster, but worse at tasks that
  need several tool calls. (The generic `thinking=False` setting is ignored by Ollama in PydanticAI 2.79.)

## 6. Run this tutorial's lessons

```bash
git clone https://github.com/pilillo/agentic-tutorial.git && cd agentic-tutorial/pydantic-ai
uv sync
MODEL=test uv run python -m lessons.l01_hello_agent            # offline, no setup
MODEL=ollama:qwen3:1.7b uv run python -m lessons.l03_tools     # local model
uv run pytest                                                  # all tests, offline
```

The lessons read the model from the `MODEL` environment variable (or a `.env` file, see
`.env.example`), so you never edit code to switch provider.

## Where next

- The [cheat sheet](cheatsheet.md) has the whole API on one page.
- [Lesson 1](01-hello-agent.md) starts the series; [lesson 9](09-extraction.md) starts the
  production patterns if you already know the basics.
