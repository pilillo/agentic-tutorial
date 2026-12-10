---
title: "Lesson 10: Routing"
description: "Classify each request into one of several typed intents, then hand it to a specialist agent or to plain code."
order: 10
---

# Lesson 10: Routing

**Goal:** send each customer message to the right handler, using an LLM only where it's needed.
**File:** [`lessons/l10_routing.py`](../lessons/l10_routing.py)

## The idea

```mermaid
flowchart LR
    M[Customer message] --> R{Router agent}
    R -->|OrderIntent| O[Plain code: add to basket]
    R -->|RefundIntent| F[Plain code: log the refund]
    R -->|QuestionIntent| Q[Question agent]
    R -->|Escalate| H[Hand over to a human]
```

One agent with a single, simple job (pick a category) is more reliable than one agent with
every tool and every instruction. And once a request is classified, many handlers don't need an
LLM at all: plain code is cheaper, faster, testable, and can't invent anything.

## The code

Each intent is a model, and its **docstring tells the router when to choose it**:

```python
class RefundIntent(BaseModel):
    """The customer wants their money back or a replacement for something they bought."""

    reason: str
    order_reference: str | None = None
```

A list as `output_type` means "exactly one of these":

```python
router = Agent(
    get_model(),
    output_type=structured([OrderIntent, RefundIntent, QuestionIntent, Escalate]),
    instructions="Classify the customer's message into exactly one of the available categories.",
)
```

Dispatch is ordinary Python, and the type checker knows every field:

```python
    match intent:
        case OrderIntent(titles=titles):
            # Deterministic code: no second LLM call needed.
            found = [INVENTORY[t.lower()]["title"] for t in titles if t.lower() in INVENTORY]
```

The router can use your cheapest model, since classification is the easiest job in the system.

## Run it

Real runs on `qwen2.5-coder:1.5b-instruct` (two runs, same result each time for routing):

```text
> Can I get Dune and Foundation please?
[OrderIntent] Added to your basket: Dune, Foundation

> The copy of Neuromancer I received has pages missing, I want my money back.
[RefundIntent] Refund request logged (ProductDefects). You'll get an email within 24h.

> Do you think Hyperion is a good starting point for space opera?
[QuestionIntent] Hyperion is often considered a great beginning point for space opera ...
The book was written by Larry Niven, ...

> This is the THIRD time my order is late. I'm calling my lawyer.
[OrderIntent] Sorry, we don't carry those.
```

## What can go wrong

- **Misrouting the case that matters most.** The legal threat went to `OrderIntent` in both runs.
  Escalations are rare in normal traffic, so a quick manual check would miss this;
  [lesson 16](16-evals.md) has dedicated cases for it.
- **The specialist invents facts.** Hyperion is by Dan Simmons, not Larry Niven (the previous run
  got it right). Routing doesn't fix accuracy; for facts, give the specialist a source
  ([lesson 15](15-rag.md)).

Practical defences: add a cheap keyword check that forces `Escalate` for words like "lawyer",
"court" or "complaint"; and with API models, add a `confidence` field and send low-confidence
cases to a human.

## In the other frameworks

- **LangGraph** ([lesson 5](../../langgraph/docs/05-routing.md)): conditional edges and `Command`. The model classifies, code decides; a rule that runs first stopped the injected log line every time.
- **Flink Agents** ([lesson 6](../../flink-agents/docs/06-events-and-branching.md)): trigger conditions over event attributes. The graph is which events trigger which actions.

## Try it

- Add the keyword pre-check for escalations, in code, before the router runs.
- Add a fifth intent, `GiftCardIntent`, without touching the dispatch. When the router picks it,
  no `case` matches and `reply` is never set: add a final `case _:` that escalates, so new intents
  fail safe.

**Next:** [Lesson 11: Guardrails](11-guardrails.md)
