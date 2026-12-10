---
title: "Lesson 2: Structured output"
description: "Pass a Pydantic model as output_type and get a validated object back instead of free text."
order: 2
---

# Lesson 2: Structured output

**Goal:** get a typed, validated Python object from the model instead of text you'd have to parse.
**File:** [`lessons/l02_structured_output.py`](../lessons/l02_structured_output.py)

## The idea

Your Pydantic model becomes a JSON schema the LLM must fill. PydanticAI validates the
response; if validation fails, it sends the error back and the model tries again. Field
descriptions become part of the prompt, so use them to say what you want.

## The code

```python
class BookRecommendation(BaseModel):
    title: str
    author: str
    year: int = Field(description="Year of first publication")
    reasons: list[str] = Field(description="Two or three short reasons to read it")


agent = Agent(
    get_model(),
    output_type=structured(BookRecommendation),
    instructions="You recommend books.",
)
```

`structured(...)` is a small helper from [`common.py`](../lessons/common.py). With API models it
returns the type unchanged: PydanticAI then asks for the output through a tool call. With
Ollama it wraps the type in `NativeOutput`, which uses Ollama's constrained JSON generation;
small models handle that much better than tool calls.

```python
    rec = result.output  # a BookRecommendation instance, fully typed
```

## Run it

Real run on `qwen2.5-coder:1.5b-instruct`:

```text
Cyberpunk 2077 by Ursula K. Le Guin (2023)
 - It explores themes similar to The Matrix, such as artificial intelligence, cybernetics, and the future of humanity.
 - The book offers a more nuanced and complex vision of the future than The Matrix, ...
 (two more reasons cut)
```

## What can go wrong

The output is **perfectly valid and completely wrong**: Ursula K. Le Guin didn't write a book
called "Cyberpunk 2077". It also gives five reasons where the description asked for "two or
three". This is the most important lesson about structured output: **a schema guarantees the
shape, not the truth.** Constraints you can check in code belong in code (lesson 5).
Facts need a source (lessons 3 and 15).

## In the other frameworks

- **LangGraph** ([lesson 3](../../langgraph/docs/03-llm-structured.md)): `with_structured_output` in a node returns a validated object, which the node writes into the state.
- **Flink Agents** ([lesson 3](../../flink-agents/docs/03-structured-output.md)): an `OutputSchema` on the chat request, or `await ctx.chat(...)` in an async action. On Ollama it cost two calls, and without a length limit ran ten times slower.

## Try it

- Enforce the "two or three" rule with `Field(min_length=2, max_length=3)` on `reasons` and watch
  the retry happen (`result.usage.requests` goes up).
- Add a `genre: Literal["cyberpunk", "space opera", "other"]` field.

**Next:** [Lesson 3: Tools](03-tools.md)
