---
title: "Lesson 2: State and reducers"
description: "What happens when two nodes write the same key, and how reducers combine updates."
order: 2
---

# Lesson 2: State and reducers

**Goal:** understand how node updates are merged, and why parallel branches need reducers.
**File:** [`lessons/l02_state_and_reducers.py`](../lessons/l02_state_and_reducers.py)

## The idea

By default, a key in the state is **last write wins**. When two nodes run in the same step
(parallel branches from one node), and both write a key, LangGraph can't choose and raises
`InvalidUpdateError`. A **reducer**, declared with `Annotated[type, reducer]`, says how to
combine updates: `operator.add` concatenates lists, `add_messages` appends messages but
replaces one with the same id.

LangGraph runs in **supersteps**: all nodes that are ready run together, then their updates
are applied, then a checkpoint is taken ([lesson 6](06-checkpointers.md)). Reducers are how
updates from the same superstep are merged.

## The code

<!-- excerpt: ../lessons/l02_state_and_reducers.py#NoReducer,WithReducer,fan_out -->
```python
class NoReducer(TypedDict):
    service: str
    evidence: list[str]  # plain key: last write wins, and two writes in one step fail


class WithReducer(TypedDict):
    service: str
    evidence: Annotated[list[str], operator.add]  # reducer: lists from each node are concatenated


def fan_out(state_schema):
    """START -> three checks in parallel -> END. They run in one step ("superstep")."""
    builder = StateGraph(state_schema)
    for node in (check_deploys, check_errors, check_runbook):
        builder.add_node(node)
        builder.add_edge(START, node.__name__)
        builder.add_edge(node.__name__, END)
    return builder.compile()
```

## Run it

```text
without a reducer: InvalidUpdateError: At key 'evidence': Can receive only one value per step. Use an Annotated key to handle multiple values.
with operator.add:
   deploys: v4.2.0 deployed 2026-12-08T08:52Z: new OrderExporter batch size (1k -> 50k)
   errors: 31% of requests failing
   runbook: OutOfMemoryError in OrderExporter: usually a batch-size chan...
add_messages: ['1:diagnose orders', '2:cause: bad deploy (v4.2.0)', '3:thanks']
```

The last line shows `add_messages` replacing message `2` instead of appending a duplicate:
that's how a graph corrects a message (for example a tool call a human edited).

## What can go wrong

- **The error only shows up at run time**, and only when the branches really run in the
  same step. A graph that works sequentially can fail the day you parallelise it.
- **A reducer applies to every write**, including the initial input. Invoking with
  `{"evidence": ["x"]}` and then returning the whole list from a node doubles it.
- **Order inside a superstep isn't guaranteed.** With `operator.add`, the three evidence lines
  can come in any order. Don't let logic depend on it.

## In the other frameworks

- **PydanticAI**: there's no shared state between steps beyond the message history and
  your `deps` ([lesson 4](../../pydantic-ai/docs/04-dependencies.md)). Parallel tool calls
  each return their own message.
- **Flink Agents** ([lesson 7](../../flink-agents/docs/07-memory.md)): actions share
  `sensory_memory` (one run) and `short_term_memory` (per key). Actions of one key never run at
  once, so there are no concurrent writes to merge.

**Next:** [Lesson 3: A model node and structured output](03-llm-structured.md)
