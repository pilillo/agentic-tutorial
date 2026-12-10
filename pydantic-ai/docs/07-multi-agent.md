---
title: "Lesson 7: Multiple agents"
description: "One agent delegates to a specialist agent through a tool, under one usage budget."
order: 7
---

# Lesson 7: Multiple agents

**Goal:** split work between a front-desk agent and a specialist, and cap the combined cost.
**File:** [`lessons/l07_multi_agent.py`](../lessons/l07_multi_agent.py)

## The idea

The simplest multi-agent pattern: a tool whose body runs another agent. The specialist can have
its own instructions, output type and even a different (cheaper or stronger) model.

## The code

```python
@front_desk.tool
async def ask_critic(ctx: RunContext[None], book_title: str) -> Review:
    """Get a professional review of a book."""
    result = await critic.run(f"Review: {book_title}", usage=ctx.usage)
    return result.output
```

`usage=ctx.usage` adds the critic's tokens to the parent run, so one limit covers both:

```python
        usage_limits=UsageLimits(request_limit=10),
```

Without a limit, two agents calling each other can loop and spend money until something times
out.

## Run it

Real run on `qwen3:1.7b` (70 s), shortened:

```text
**Dune (1965)**
- **Critics' Take**: A groundbreaking science fiction masterpiece that delves into power dynamics, ecology, and politics on a desert planet. ...
- **Rating**: 4/5

**Neuromancer (1984)**
- **Critics' Take**: A cyberpunk classic that pioneers techno-futurism and explores themes of digital identity and societal collapse. ...
- **Rating**: 4/5

Total usage (both agents): RunUsage(cache_read_tokens=331, input_tokens=1159, output_tokens=1244, requests=4, tool_calls=2)
```

The front desk called the critic twice (`tool_calls=2`), and the usage line covers all 4 model
requests across both agents, thanks to `usage=ctx.usage`.

## When to use which pattern

| Pattern | Use when | Lesson |
|---|---|---|
| Agent inside a tool (delegation) | the main agent decides *if and when* to ask a specialist | 7 |
| Classify, then hand off (routing) | each request goes to exactly one handler | 10 |
| Your code calls agents in sequence | the steps are fixed (extract, check, reply) | 9, 14 |

## In the other frameworks

- **LangGraph** ([lesson 12](../../langgraph/docs/12-subgraphs-and-supervisor.md)): a compiled graph is a node. A supervisor routes between specialist subgraphs, with the loop capped in code.
- **Flink Agents** ([lesson 6](../../flink-agents/docs/06-events-and-branching.md)): actions and agents are connected by events and topics; [the pipeline](../../docs/pipeline.md) connects agents across all three frameworks.
- **All patterns**, built on a plain loop and compared: [several agents](../../docs/multi-agent.md).

## Try it

- Give `critic` a different model than `front_desk` (e.g. a larger one) and compare the reviews.
- Set `request_limit=2` and see `UsageLimitExceeded`.

**Next:** [Lesson 8: Testing](08-testing.md)
