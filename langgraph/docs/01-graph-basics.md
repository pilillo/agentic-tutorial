---
title: "Lesson 1: Graph basics"
description: "A graph is state, nodes and edges. No model needed."
order: 1
---

# Lesson 1: Graph basics

**Goal:** see what LangGraph actually runs, before any model is involved.
**File:** [`lessons/l01_graph_basics.py`](../lessons/l01_graph_basics.py)

## The idea

LangGraph is a runtime for **functions over a shared state**. You declare:

- a **state** schema (a `TypedDict`, dataclass or Pydantic model);
- **nodes**: functions that take the state and return a *partial update*;
- **edges**: which node runs after which, from `START` to `END`.

`compile()` checks the wiring and returns a runnable graph. Models, tools and agents come
later. They are just things a node calls. That's the main difference from PydanticAI, where the
agent loop is the product and is hidden, and from Flink Agents, where actions are triggered
by events instead of edges.

## The code

<!-- excerpt: ../lessons/l01_graph_basics.py#IncidentState,gather_context,assess,build_graph -->
```python
class IncidentState(TypedDict, total=False):
    service: str
    message: str
    deploys: str
    runbook: str
    severity: str


def gather_context(state: IncidentState) -> dict:
    # Return only the keys you change: LangGraph merges them into the state.
    return {"deploys": recent_deploys(state["service"]), "runbook": runbook(state["service"])}


def assess(state: IncidentState) -> dict:
    recent = "deployed 2026-12-08" in state["deploys"]
    return {"severity": "high" if recent or "refused" in state["message"] else "medium"}


def build_graph():
    builder = StateGraph(IncidentState)
    builder.add_node(gather_context)  # the node's name is the function's name
    builder.add_node(assess)
    builder.add_edge(START, "gather_context")
    builder.add_edge("gather_context", "assess")
    builder.add_edge("assess", END)
    return builder.compile()  # checks the wiring: unknown nodes, unreachable nodes...
```

The incidents come from the [pipeline samples](../../pipeline/samples/): real output of the
Flink Agents log-triage job, which opened three incidents from six log lines.
`load_incidents()` in [ops.py](../lessons/ops.py) joins each incident to its triage result.

## Run it

```bash
uv run python -m lessons.l01_graph_basics
```

```text
graph TD;
	__start__([<p>__start__</p>]):::first
	gather_context(gather_context)
	assess(assess)
	__end__([<p>__end__</p>]):::last
	__start__ --> gather_context;
	gather_context --> assess;
	assess --> __end__;

INC-67985d22 orders        severity=high
   deploys: v4.2.0 deployed 2026-12-08T08:52Z: new OrderExporter batch size (1k -> 50k)
INC-5bac1d21 orders        severity=high
   deploys: v4.2.0 deployed 2026-12-08T08:52Z: new OrderExporter batch size (1k -> 50k)
INC-5fcf7015 payments-api  severity=medium
   deploys: v7.9.3 deployed 2026-12-05T14:00Z: dependency bumps
```

`draw_mermaid()` prints the graph as a Mermaid diagram (paste it into any Mermaid viewer).

## What can go wrong

- **Returning the whole state from a node.** It works, but every key you return is
  "written", which matters once keys have reducers ([lesson 2](02-state-and-reducers.md)):
  a list returned whole is appended to itself. Return only what changed.
- **A node that's unreachable or an edge to an unknown name** fails at `compile()`, not at
  run time. Good: wiring errors show up before the first incident does.

## In the other frameworks

- **PydanticAI** ([lesson 1](../../pydantic-ai/docs/01-hello-agent.md)): the unit is an
  `Agent`, and its loop (model, tools, model…) is built in. You don't write the graph.
- **Flink Agents** ([lesson 1](../../flink-agents/docs/01-workflow-agent.md)): actions
  subscribe to event types and send events; the "edges" are which events an action emits.
  Each stream record is one run, and runs for the same key never overlap.

## Try it

- Add a node `notify` after `assess` that only runs for `high` severity. You need
  [lesson 5](05-routing.md) for that: try with plain edges first and see why you can't.

**Next:** [Lesson 2: State and reducers](02-state-and-reducers.md)
