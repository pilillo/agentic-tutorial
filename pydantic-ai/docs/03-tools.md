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

Real run on `qwen3:1.7b` with thinking on (47 s). The trace shows the loop: think, call,
read, think again. The model even checked the other books' stock before answering:

```text
Neuromancer is currently not available in stock. However, we have the following titles available:

- **Dune** by Frank Herbert - $12.50 | 4 copies in stock
- **Foundation** by Isaac Asimov - $11.00 | 7 copies in stock

--- message trace ---
  UserPromptPart: Is Neuromancer available? If not, what else do you have?
    ThinkingPart: Okay, the user is asking if Neuromancer is available. I need to check the invent
    ToolCallPart: {}
  ToolReturnPart: ['dune', 'neuromancer', 'foundation']
    ThinkingPart: Okay, the user asked if Neuromancer is available. I called list_books and got th
    ToolCallPart: {"book_id":"neuromancer"}
  ToolReturnPart: {'title': 'Neuromancer', 'author': 'William Gibson', 'price': 9.9, 'stock': 0}
    (two more check_stock calls, for dune and foundation)
        TextPart: Neuromancer is currently not available in stock. However, we have the following
```

Note the `$`: the shop prices are in euros, but nothing told the model, so it guessed. Put units
in your tool results (`"price_eur": 12.5`) or the instructions.

## What can go wrong

Tool calling is where small models differ most. Measured on a 2019 Intel MacBook (CPU only),
5 runs per case, December 2026:

| Model | 1 tool ("Is Dune in stock?") | Lesson 3 (2 steps) | Seconds per run |
|---|---|---|---|
| `qwen2.5-coder:1.5b-instruct` | 0/5 real calls | 0/5 | ~2 |
| `qwen3:1.7b`, thinking on | 5/5 correct | 4/5 correct | 21 / 72 |
| `qwen3:1.7b`, thinking off | 5/5 correct | **1/5 correct** | 2.5 / 4 |

Three different failures:

- **Wrong format.** `qwen2.5-coder` lists `tools` among its capabilities in `ollama show`, yet
  every run *wrote* the call as text instead of making it:

  ```text
  {"name": "check_stock", "arguments": {"book_id": "dune"}}
  ```

  Ollama only recognises a call wrapped in `<tool_call>` tags, so the user saw raw JSON.
  "Instruct" and "supports tools" don't mean "calls tools reliably": measure it.
- **Wrong arguments.** With two tools, the same model also invented ids (`"NMM"`, `"00001"`) or
  copied the schema into the arguments.
- **Stopping too early.** Without thinking, `qwen3:1.7b` called `list_books`, never called
  `check_stock`, and answered *"Neuromancer is available"*. It's out of stock. A real tool call
  followed by an invented conclusion is the hardest failure to spot.

**Thinking** (the model reasons before answering) costs time on a CPU, and agents pay it on every
step. Turn it off for single-step tasks and keep it on when the agent must chain tools. In this
tutorial, `THINKING=off` turns it off for Ollama models (see
[`common.py`](../lessons/common.py)).
## In the other frameworks

- **LangGraph** ([lesson 4](../../langgraph/docs/04-tools.md)): the same loop, built by hand from a model node and a `ToolNode`, or prebuilt with `create_agent`. You can edit the loop, because it is your graph.
- **Flink Agents** ([lesson 4](../../flink-agents/docs/04-tools.md)): `@tool` resources, run by a built-in action. A wrong argument name made every call fail, and the model only heard "execute failed".

## Try it

- Add a `search_by_author(author: str)` tool and ask "What do you have by Asimov?".
- Delete the docstring of `check_stock` and see whether the model still uses it correctly.

**Next:** [Lesson 4: Dependencies](04-dependencies.md)
