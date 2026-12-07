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
    output_type=Order,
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

With `MODEL=test` the fake model always invents the id `"a"`, can't read error messages, and
so fails every retry. That shows the failure path:

```text
Gave up: Exceeded maximum output retries (3)
```

With a tool-capable model, the expected path is: the model first orders 10 copies, the
validator answers "only 7 in stock; order the maximum available", and the second attempt
comes back as `book_id='foundation' quantity=7`. [Lesson 8](08-testing.md) tests exactly that
path with a scripted model, so you know the validator works whatever the real model does.

## Try it

- Add a rule: orders over 100 EUR must be split. Where does the check go?
- Set `retries=0` and see what happens to a correctable mistake.

**Next:** [Lesson 6: Chat and streaming](06-chat-and-streaming.md)
