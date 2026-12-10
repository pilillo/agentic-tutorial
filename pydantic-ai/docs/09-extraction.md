---
title: "Lesson 9: Structured extraction from messy input"
description: "Turn emails, PDFs and images into typed data without invented values, and check the result against the source."
order: 9
---

# Lesson 9: Structured extraction from messy input

**Goal:** turn a free-form customer email into an order your code can process, and stop the model
from inventing data along the way.
**File:** [`lessons/l09_extraction.py`](../lessons/l09_extraction.py)

Extraction is probably the most common LLM task in real systems: emails, support tickets, invoices,
CVs and forms all become rows in a database. It's also where invented values do the most damage,
because nobody reads the output before it's stored.

## The idea

Four rules, each visible in the code:

1. **Optional means "may be missing".** Anything the text might not mention gets a default of
   `None` or `[]`, and the instructions say "leave it empty rather than guess". If a field is
   required, the model *will* fill it, inventing a value if it has to.
2. **Constrain values.** Use `Literal` for categories, `Field(ge=1)` for numbers, and
   `Field(description=...)` to explain anything ambiguous.
3. **Give the model context it can't know**, such as today's date, so "next Friday" can become a date.
4. **Check the result against the source.** Here, every extracted title must appear in the email.

## The code

The schema: nested models, optional fields and literals.

```python
class OrderLine(BaseModel):
    title: str = Field(description="Book title only, as written by the customer")
    author: str | None = None
    quantity: int = Field(1, ge=1)
    format: Literal["paperback", "hardcover", "ebook"] | None = None
```

```python
class CustomerRequest(BaseModel):
    customer_name: str | None = None
    email: str | None = None
    items: list[OrderLine] = Field(default_factory=list)
    shipping_address: Address | None = None
    needed_by: date | None = Field(None, description="Deadline as an ISO date, resolved from relative dates")
    is_gift: bool = False
    sentiment: Literal["positive", "neutral", "negative"]
```

Dynamic instructions supply the date:

```python
@agent.instructions
def today() -> str:
    return f"Today is {date.today():%A %Y-%m-%d}."
```

And a validator compares the output to the input (`ctx.prompt`):

```python
@agent.output_validator
def titles_must_come_from_the_source(ctx: RunContext[None], req: CustomerRequest) -> CustomerRequest:
    if isinstance(ctx.prompt, str):  # we can only check text inputs
        invented = [i.title for i in req.items if i.title.lower() not in ctx.prompt.lower()]
        if invented:
            raise ModelRetry(f"These titles don't appear in the message: {invented}. Copy titles verbatim.")
    return req
```

PDFs and images go through the same agent; only the prompt changes:

```python
        prompt = ["Extract the request from this document.", BinaryContent(path.read_bytes(), media_type=media_type)]
```

## Run it

```bash
MODEL=ollama:qwen2.5-coder:1.5b-instruct uv run python -m lessons.l09_extraction
uv run python -m lessons.l09_extraction scanned_order.pdf    # needs a multimodal model
```

The input email asks for 2 hardcover copies of Dune and one Foundation, as a gift, before next
Friday, and asks whether Neuromancer is available as an ebook.

**Run 1** (`qwen2.5-coder:1.5b-instruct`, Monday 2026-12-07), excerpt:

```text
  "items": [
    { "title": "Dune", "quantity": 2 },
    { "title": "Foundation", "quantity": 1 }
  ],
  "needed_by": "2026-12-12",
  "is_gift": true,
  "open_questions": [
    "Any chance they arrive before next Friday?",
    "Also, do you have Neuromancer as an ebook?"
  ]
```

**Run 2**, same model and same email (Tuesday 2026-12-08):

```text
{
  "customer_name": "Ada Byrne",
  "email": "ada.byrne@example.com",
  "items": [],
  "shipping_address": { "street": "12 Elm Street", "city": "Dublin", "country": "Ireland" },
  "needed_by": "2026-12-14",
  "is_gift": true,
  "sentiment": "positive",
  "open_questions": [ "Do you have Neuromancer as an ebook?" ]
}
```

## What can go wrong

The two runs show the typical failures:

- **Missing data:** run 2 extracted *no books at all*, and run 1 lost "hardcover". The validator
  only catches invented titles, not missing ones.
- **Relative dates:** "next Friday" became a Saturday in run 1 and a Monday in run 2, even though
  the model was told today's date. Small models are bad at calendar arithmetic.
- **Run-to-run variation:** same input, different output. One good run proves nothing;
  [lesson 16](16-evals.md) shows how to measure.

How to fix each:

| Problem | Fix |
|---|---|
| Missing items | Add a validator: if the text mentions copies or titles and `items` is empty, `ModelRetry`. Or use a bigger model. |
| Wrong dates | Don't let the model compute dates: extract the raw phrase (`needed_by_text: str`) and convert it in code. |
| Invented values | Optional fields and source checks, as above. |

## In the other frameworks

- **LangGraph** ([lesson 3](../../langgraph/docs/03-llm-structured.md)): extraction is a structured-output node; checking against the source is the next node.
- **Flink Agents** ([lesson 3](../../flink-agents/docs/03-structured-output.md), [lesson 10](../../flink-agents/docs/10-datastream-and-windows.md)): structured output per record, on a stream: the same extraction, for every event.

## Try it

- Replace `needed_by` with `needed_by_text: str | None` and resolve it in Python. That's the robust
  version of this lesson.
- Add the "items can't be empty if a title is mentioned" validator and rerun until you see it fire.
- Photograph a handwritten note and pass the image file (needs a vision model such as an API model).

**Next:** [Lesson 10: Routing](10-routing.md)
