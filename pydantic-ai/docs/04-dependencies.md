---
title: "Lesson 4: Dependencies and RunContext"
description: "Pass per-run state (the user, a database) to tools and instructions instead of using globals."
order: 4
---

# Lesson 4: Dependencies and RunContext

**Goal:** make one agent serve many users safely, by passing who they are and what they may see into each run.
**File:** [`lessons/l04_dependencies.py`](../lessons/l04_dependencies.py)

## The idea

Declare a `deps_type`, pass a `deps` object to each run, and read it in tools and instructions
through `ctx.deps`. The agent itself stays stateless and shared, and tests can swap the
dependencies (a fake database, a test user) without touching the agent.

## The code

```python
@dataclass
class ShopDeps:
    customer_name: str
    loyalty_discount: float  # e.g. 0.1 = 10%
    inventory: dict[str, dict]


agent = Agent(get_model(), deps_type=ShopDeps)
```

Instructions can be computed per run:

```python
@agent.instructions
def personalise(ctx: RunContext[ShopDeps]) -> str:
```

And tools receive the same context when you use `@agent.tool` instead of `tool_plain`:

```python
@agent.tool
def get_price(ctx: RunContext[ShopDeps], book_id: str) -> str:
    """Get the customer's discounted price for a book id (e.g. 'dune')."""
    book = ctx.deps.inventory.get(book_id.lower())
```

Note the design: **the discount is applied in code, not by the model.** Arithmetic and business
rules belong in tools; the model chooses which tool to call and phrases the answer.

```python
    deps = ShopDeps(customer_name="Ada", loyalty_discount=0.15, inventory=INVENTORY)
    result = agent.run_sync("How much would Dune and Foundation cost me?", deps=deps)
```

## Run it

Real run on `qwen3:1.7b` (25 s):

```text
Here are the discounted prices for the books:

- **Dune**: €10.62 (Original: €12.50, Discount: 12.50 EUR)
- **Foundation**: €9.35 (Original: €11.00, Discount: 1.65 EUR)
```

Both prices are right, because the tool calculated them. The "Discount: 12.50 EUR" for Dune is
wrong (it's 1.88), because the model worked it out itself from the tool's text. The lesson in
one line: **anything the model computes can be wrong; anything your code computes isn't.** If
users should see the discount, return it from the tool.

## In the other frameworks

- **LangGraph** ([lesson 2](../../langgraph/docs/02-state-and-reducers.md)): per-run data lives in the graph's state, which every node reads and updates; reducers decide how two updates to one key combine.
- **Flink Agents** ([lesson 1](../../flink-agents/docs/01-workflow-agent.md), [lesson 2](../../flink-agents/docs/02-chat-models-and-prompts.md)): per-run data arrives with the event, and runs for one key never overlap. Shared clients are resources declared on the agent.

## Try it

- Add a `member_since: int` field and make the discount depend on it.
- Write a test with `loyalty_discount=0.5`; [lesson 8](08-testing.md) shows how.

**Next:** [Lesson 5: Retries and validation](05-retries-and-validation.md)
