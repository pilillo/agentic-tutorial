---
title: "Lesson 1: Your first agent"
description: "An agent is a model plus instructions. Run it, read the output and the token usage."
order: 1
---

# Lesson 1: Your first agent

**Goal:** create an agent, run it, and read its answer and cost.
**File:** [`lessons/l01_hello_agent.py`](../lessons/l01_hello_agent.py)

## The idea

An `Agent` bundles a model with instructions (the system prompt). You create it once, usually
at module level, and run it as many times as you like: it holds no conversation state.

## The code

```python
agent = Agent(
    get_model(),
    instructions="You are a friendly bookshop assistant. Answer in one or two sentences.",
)
```

`get_model()` reads the `MODEL` environment variable, so the same code runs on Anthropic,
OpenAI, Ollama or the offline test model. In your own code you'd simply write
`Agent("anthropic:claude-sonnet-5-5", ...)`.

```python
    result = agent.run_sync("Recommend a classic science-fiction novel.")
    print(result.output)
    print("\nUsage:", result.usage)
```

`result.usage` counts tokens and model requests. Keep an eye on it from the start; it's
your cost.

## Run it

```bash
MODEL=ollama:qwen2.5-coder:1.5b-instruct uv run python -m lessons.l01_hello_agent
```

Real run on `qwen2.5-coder:1.5b-instruct`:

```text
A classic science-fiction novel that is recommended for many readers is "The Hitchhiker's Guide to the Galaxy" by Douglas Adams.

Usage: RunUsage(cache_read_tokens=6, input_tokens=35, output_tokens=28, requests=1)
```

## In the other frameworks

- **LangGraph** ([lesson 1](../../langgraph/docs/01-graph-basics.md)): the unit is a graph of state, nodes and edges, not an agent. A model call is one node among others ([lesson 3](../../langgraph/docs/03-llm-structured.md)).
- **Flink Agents** ([lesson 1](../../flink-agents/docs/01-workflow-agent.md), [lesson 2](../../flink-agents/docs/02-chat-models-and-prompts.md)): an agent is actions triggered by events, one run per record. The model, its connection and the prompt are resources the actions use by name.

## Try it

- Make the instructions stricter ("only recommend books published before 1970") and run it a few times.
- Run with `MODEL=test`. The answer is fake, but the code path is the same; that's what lesson 8 builds on.

**Next:** [Lesson 2: Structured output](02-structured-output.md)
