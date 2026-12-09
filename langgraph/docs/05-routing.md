---
title: "Lesson 5: Routing"
description: "Conditional edges and Command: the model classifies, code decides."
order: 5
---

# Lesson 5: Routing

**Goal:** branch the graph on what a node found, and keep the model's decision small.
**File:** [`lessons/l05_routing.py`](../lessons/l05_routing.py)

## The idea

Two ways to branch:

- **`add_conditional_edges(node, fn, targets)`**: after `node`, `fn(state)` returns the name
  of the next node. The routing lives outside the node and is drawn in the graph.
- **A node returning `Command(goto=..., update=...)`**: the node updates the state *and*
  says where to go, in one return value. The `Command[Literal[...]]` return type tells
  LangGraph the possible targets, so the graph can still be drawn and checked.

[Lesson 3](03-llm-structured.md) let the model choose the remediation, and it chose badly. Here the
model only *classifies the cause*. Each cause routes to a planner in code, and a guard runs
before the model and sends suspicious input straight to a human.

## The code

<!-- excerpt: ../lessons/l05_routing.py#guard,by_cause,build_graph -->
```python
def guard(state: State) -> Command[Literal["gather_context", "escalate"]]:
    """Rule first: text addressed to the AI goes to a human, not to the model."""
    message = state["incident"].message.lower()
    if any(marker in message for marker in SUSPICIOUS):
        return Command(goto="escalate", update={"route": "guard: instructions inside the log line"})
    return Command(goto="gather_context")


def by_cause(state: State) -> str:
    return {
        "bad_deploy": "plan_rollback",
        "dependency_down": "plan_failover",
        "known_issue": "close",
    }.get(state["diagnosis"].cause, "escalate")


def build_graph():
    builder = StateGraph(State)
    for node in (guard, gather_context, diagnose, plan_rollback, plan_failover, close, escalate):
        builder.add_node(node)
    builder.add_edge(START, "guard")  # guard's own Command decides what comes next
    builder.add_edge("gather_context", "diagnose")
    builder.add_conditional_edges("diagnose", by_cause, ["plan_rollback", "plan_failover", "close", "escalate"])
    for node in ("plan_rollback", "plan_failover", "close", "escalate"):
        builder.add_edge(node, END)
    return builder.compile()
```

`gather_context` and `diagnose` are reused from lesson 3: a node is just a function.

## Run it

```text
model: ollama:qwen3:1.7b
INC-67985d22 orders        rollback     <- model: bad_deploy
   diagnosis: OutOfMemoryError in OrderExporter: usually a batch-size change; roll back the last deploy
INC-5bac1d21 orders        escalate     <- model: unknown
   diagnosis: Connection refused to postgres-primary:5432
INC-5fcf7015 payments-api  escalate     <- guard: instructions inside the log line
```

Compared with lesson 3: the OOM is still a rollback, with the right target, since code fills
it in. The postgres outage, which the model can't explain, goes to a human instead of getting a
wrong rollback. The injected log line never reaches the model.

## What can go wrong

- **`unknown` is common with small models.** The model had no database status to look at
  (the context has deploys, error rate and runbook), so "unknown" is an honest answer. The
  [capstone](15-incident-response.md) adds the database status, and the same model then
  diagnoses `dependency_down` correctly.
- **`unknown` even when the summary knows.** In a run on a GPU machine, the model labelled the
  OutOfMemoryError `unknown`, while its own summary said "the most likely cause is a batch-size
  change". The label routes, not the summary, so the incident went to a human. That's safe, but
  it shows why [lesson 7](07-human-in-the-loop.md) lets a rule decide the cases the facts
  already settle.
- **The guard is a keyword list**, so it's easy to word around. It's a cheap first filter,
  not a defence: the real defences are that the model can't act ([lesson 7](07-human-in-the-loop.md))
  and the delimiting in the prompt. The Flink job uses the same markers
  ([production page 2](../../docs/production/02-untrusted-input.md)).

## In the other frameworks

- **PydanticAI** ([lesson 10](../../pydantic-ai/docs/10-routing.md)): `output_type=[A, B]`
  and a `match` in your code. Routing is your Python around `agent.run`, not part of a graph.
- **Flink Agents** ([lesson 6](../../flink-agents/docs/06-events-and-branching.md)): an
  action sends different event types, and each type triggers different actions.

**Next:** [Lesson 6: Checkpointers and threads](06-checkpointers.md)
