---
title: "Lesson 3: Tools"
description: "Let the model call your Python functions, and read the trace to see what happened."
order: 3
---

# Lesson 3: Tools

**Goal:** give the agent functions it can call, so it answers from your data instead of memory.
**File:** [`lessons/l03_tools.py`](../lessons/l03_tools.py)

## The idea

```mermaid
sequenceDiagram
    participant You
    participant Agent
    participant LLM
    participant Tool as check_stock()
    You->>Agent: "Is Neuromancer available?"
    Agent->>LLM: prompt + tool schemas
    LLM-->>Agent: call check_stock("neuromancer")
    Agent->>Tool: run your function
    Tool-->>Agent: {"stock": 0, ...}
    Agent->>LLM: tool result
    LLM-->>Agent: "Sorry, it's out of stock, but…"
    Agent-->>You: result.output
```

The model never runs your code: it *asks* for a call, PydanticAI runs it and sends the
result back. That loop repeats until the model answers.

## The code

```python
@agent.tool_plain
def check_stock(book_id: str) -> dict:
    """Return title, author, price and stock for a book.

    Args:
        book_id: the book id, as returned by list_books.
    """
    return INVENTORY.get(book_id.lower(), {"error": f"unknown book {book_id!r}"})
```

- The **signature** becomes the tool's JSON schema; the **docstring**, including `Args:`, becomes
  its description. The model reads both to decide when and how to call it, so write them as if
  for a new colleague.
- Return errors as data (`{"error": ...}`) for things the model can recover from. It reads the
  error and can try another id.
- `tool_plain` is for functions that need no context; lesson 4 introduces `@agent.tool`.

## Run it

The lesson prints the full message trace. This is from `MODEL=test`, where the fake model calls
every tool once with placeholder arguments. The output is meaningless, but the structure is real:

```text
  UserPromptPart: Is Neuromancer available? If not, what else do you have?
    ToolCallPart: {}
    ToolCallPart: {'book_id': 'a'}
  ToolReturnPart: ['dune', 'neuromancer', 'foundation']
  ToolReturnPart: {'error': "unknown book 'a'"}
        TextPart: {"list_books":["dune","neuromancer","foundation"],"check_stock":{"error":"unknow
```

## What can go wrong

Tool calling needs a capable model. On `qwen2.5-coder:1.5b-instruct` the model *wrote* the call
as text instead of making it, so the user saw raw JSON:

```text
{"name": "check_stock", "arguments": {"book_id": "Neuromancer"}}
```

Use `qwen3:4b` or larger locally, or an API model.

## Try it

- Add a `search_by_author(author: str)` tool and ask "What do you have by Asimov?".
- Delete the docstring of `check_stock` and see whether the model still uses it correctly.

**Next:** [Lesson 4: Dependencies](04-dependencies.md)
