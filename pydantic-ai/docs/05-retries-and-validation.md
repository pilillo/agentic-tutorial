---
title: "Lesson 5: Retries and validation"
description: "Enforce rules a schema can't express. Raise ModelRetry and the model corrects itself."
order: 5
---

# Lesson 5: Retries and validation

**Goal:** enforce business rules on the model's output, and let it fix its own mistakes.
**File:** [`lessons/l05_retries_and_validation.py`](../lessons/l05_retries_and_validation.py)

## The idea

A schema checks types. Your rules ("only order what's in stock") need code. Raise `ModelRetry`
from an output validator or a tool, and PydanticAI sends your message to the model, which
tries again, up to `retries` times. After that you get `UnexpectedModelBehavior`.

## The code

```python
agent = Agent(
    get_model(),
    output_type=structured(Order),
    retries=3,
```

```python
@agent.output_validator
def check_order(ctx: RunContext[None], order: Order) -> Order:
    book = INVENTORY.get(order.book_id)
    if book is None:
        raise ModelRetry(f"{order.book_id!r} is not a valid id; use one of {list(INVENTORY)}")
```

The retry message is a prompt: say what's wrong *and* what to do instead. "Invalid" alone
gives the model nothing to work with.

```python
    except UnexpectedModelBehavior as e:
        # Raised when the model still fails validation after `retries` attempts.
```

## Run it

Real run on `qwen3:1.7b`: the customer asks for ten copies, only seven are in stock. The
messages show the self-correction:

```text
   model: { "book_id": "foundation", "quantity": 10 }     <- first attempt
   (validator: only 7 copies of Foundation in stock; order the maximum available instead)
   model: { "book_id": "foundation", "quantity": 7 }      <- corrected
OUTPUT book_id='foundation' quantity=7 | requests=2 | 13s
```

Same result in 2 of 2 runs. [Lesson 8](08-testing.md) tests this exact path with a scripted
model, so it stays true whatever model you use.

## What can go wrong

The first version of this lesson asked for the order through a tool call, the PydanticAI
default for structured output. On `qwen3:1.7b` it failed every time with
`Exceeded maximum output retries (3)`. Its thinking showed why:

```text
think: ... I need to call the function with book_id "foundation" and quantity 10.
       Make sure the tool call is properly formatted in XML tags.
think: ... The system messages are just reminders and don't affect the response.
```

It planned the call, then ended its turn without making it, and dismissed the retry messages
as "just reminders". Switching to `structured(Order)`, which on Ollama uses constrained JSON
instead of a tool call, fixed it. On small local models, prefer `NativeOutput` for structured
results, and keep tool calls for actual tools.

With `MODEL=test` you'll see the other failure path: the fake model always invents the id `"a"`
and can't read error messages, so it fails every retry and the lesson prints
`Gave up: Exceeded maximum output retries (3)`.

## In the other frameworks

- **LangGraph** ([lesson 3](../../langgraph/docs/03-llm-structured.md), [lesson 5](../../langgraph/docs/05-routing.md)): a check is code in a node. A retry is an edge back to the model's node, which you draw yourself.
- **Flink Agents** ([lesson 3](../../flink-agents/docs/03-structured-output.md), [lesson 5](../../flink-agents/docs/05-react-agent.md)): an `OutputSchema` on the chat request, and you parse and check the response event yourself, in an action. `ReActAgent` leaves nowhere to put rules of your own.

## Try it

- Add a rule: orders over 100 EUR must be split. Where does the check go?
- Set `retries=0` and see what happens to a correctable mistake.

**Next:** [Lesson 6: Chat and streaming](06-chat-and-streaming.md)
