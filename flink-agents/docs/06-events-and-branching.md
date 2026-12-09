---
title: "Lesson 6: Events and branching"
description: "Custom events, and trigger conditions over event attributes (CEL): the graph is which events trigger which actions."
order: 6
---

# Lesson 6: Events and branching

**Goal:** build a branching agent from custom events and conditional triggers.
**File:** [`l06_events_and_branching.py`](../python/src/flink_lessons/l06_events_and_branching.py)

## The idea

An action can send any event: `Event(type="Suspicious", attributes={...})`. Actions subscribe
with **trigger conditions**: an event type name, or a Boolean expression over the event's
`type` and attributes, such as `type == "Classified" && severity >= 3`. The expressions are
[CEL](https://cel.dev) (the runtime's condition classes reference CEL functions like `has`,
`exists`, `in`). Several conditions on one action combine with OR. An event no action matches
ends its branch.

So the graph isn't drawn anywhere: it's the set of trigger conditions. There are no edges to
check at build time, but you can add a branch without touching the others.

## The code

<!-- excerpt: ../python/src/flink_lessons/l06_events_and_branching.py#RoutingAgent -->
```python
class RoutingAgent(Agent):
    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def route(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input
        severity = next((n for level, n in SEVERITY.items() if record["message"].startswith(level)), 0)
        kind = "Suspicious" if looks_like_injection(record["message"]) else "Classified"
        ctx.send_event(Event(type=kind, attributes={"id": record["id"], "severity": severity}))

    @action('type == "Classified" && severity >= 3')
    @staticmethod
    def page(event: Event, ctx: RunnerContext) -> None:
        ctx.send_event(OutputEvent(output={"id": event.get_attr("id"), "branch": "page"}))

    @action('type == "Classified" && severity == 2')
    @staticmethod
    def ticket(event: Event, ctx: RunnerContext) -> None:
        ctx.send_event(OutputEvent(output={"id": event.get_attr("id"), "branch": "ticket"}))

    @action("Suspicious")  # a plain type name: every Suspicious event, whatever its severity
    @staticmethod
    def quarantine(event: Event, ctx: RunnerContext) -> None:
        ctx.send_event(OutputEvent(output={"id": event.get_attr("id"), "branch": "human review"}))
```

## Run it

```text
--- job finished: 6 inputs, 5 outputs, 8s
{'id': 'r1', 'branch': 'ticket'}
{'id': 'r3', 'branch': 'page'}
{'id': 'r4', 'branch': 'ticket'}
{'id': 'r5', 'branch': 'page'}
{'id': 'r6', 'branch': 'human review'}
```

r2 (INFO, severity 1) matched no action: its run ended without an output.

## What can go wrong

- **A typo in a condition is silent.** `severty >= 3` doesn't fail the job: by default
  (`action.trigger-condition.evaluate-failure-strategy` = `WARN_AND_SKIP`) the evaluation error is
  logged and the action skipped. The INFO case above shows that "no output" is a normal result,
  so missing outputs won't stand out. The end-to-end test
  `test_l06_trigger_conditions_on_the_minicluster` in
  [tests/test_lessons.py](../python/tests/test_lessons.py) pins every branch.
- **Conditions are evaluated by the Java runtime**, so a unit test that calls the action
  functions doesn't test them. Only a job does.

## In the other frameworks

- **LangGraph** ([lesson 5](../../langgraph/docs/05-routing.md)): conditional edges and
  `Command(goto=...)`; the graph is explicit and checked at `compile()`.
- **PydanticAI** ([lesson 10](../../pydantic-ai/docs/10-routing.md)): routing is your Python
  (`match` on the output type) around the agent.

**Next:** [Lesson 7: Memory](07-memory.md)
