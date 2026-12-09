---
title: "Lesson 4: Tools"
description: "@tool resources run by the built-in tool action. A wrong argument name made every call fail, and the model answered anyway."
order: 4
---

# Lesson 4: Tools

**Goal:** let the model call functions, and see what happens when a call fails.
**File:** [`l04_tools.py`](../python/src/flink_lessons/l04_tools.py)

## The idea

`@tool` turns a function into a tool resource; its docstring describes the parameters to the
model. The chat setup lists the tools the model may use, by name. When the model asks for tool
calls, the **built-in tool action** runs them and sends the results back to the model. Your
actions only see the final `ChatResponseEvent`. A tool that raises doesn't fail the job: the
model is told "Tool `name` execute failed." and carries on.

## The code

<!-- excerpt: ../python/src/flink_lessons/l04_tools.py#ToolAgent.investigator,ToolAgent.lookup_known_issue,ToolAgent.error_rate -->
```python
@chat_model_setup
@staticmethod
def investigator() -> ResourceDescriptor:
    return chat_setup(tools=["lookup_known_issue", "error_rate"])  # names of the tool resources


@tool
@staticmethod
def lookup_known_issue(service: str, description: str) -> str:
    """Look up known issues for a service.

    Parameters
    ----------
    service : str
        The service that logged the line, e.g. payments-api.
    description : str
        A short description of the problem.
    """
    result = backends.lookup_known_issue(service, description)
    log_call(f"lookup_known_issue({service!r}, {description!r}) -> {result[:70]}")
    return result


@tool
@staticmethod
def error_rate(service: str) -> str:
    """Current share of failing requests for a service.

    Parameters
    ----------
    service : str
        The service, e.g. orders.
    """
    log_call(f"error_rate({service!r}) -> raises ConnectionError")
    raise ConnectionError("metrics backend unreachable")  # a tool that always fails
```

`error_rate` always raises, to see what the model does with a failing tool. Tools run inside
the Flink JVM, where `print()` doesn't reach your console, so they log to a file instead.

## Run it

```text
model: qwen3:1.7b
--- job finished: 2 inputs, 2 outputs, 23s
{'id': 'r1', 'answer': 'The issue is a known one, tracked with the payment provider. The error rate is currently low, and no action is required.'}
{'id': 'r5', 'answer': 'The service "orders" has a high error rate, and there is a known issue related to the connection to the PostgreSQL database. Someone must act to resolve the issue.'}
tool calls:
   lookup_known_issue('payments-api', 'WARN card declined: psp gateway timeout after 30s, retrying') -> {"status": "found", "id": "KI-101", "summary": "The payment provider's
   error_rate('payments-api') -> raises ConnectionError
   error_rate('orders') -> raises ConnectionError
```

r1's known issue is right (KI-101, from the tool). Both error rates are invented: "currently
low", "high error rate", though the tool failed every time. For r5 the model didn't look up
known issues at all, and claimed one.

## What can go wrong

The first version named the parameter `source` (the record's field name). The answers were
just as confident, and the tool log was empty: **no tool ran at all**. The trace log
([lesson 12](12-observability.md)) showed why:

```text
INVALID_ARGUMENT /: additionalProperties
"error":"Tool `lookup_known_issue` execute failed."
```

The model called the tools with `service` (the word the question used); the arguments failed
schema validation, and the model was only told "execute failed", not why. It then answered as
if it knew. Two lessons:

- **Name parameters with the words your prompt uses.** Renaming `source` to `service` fixed it.
- **A failed tool call reaches the model without the reason, and the model fills the gap.**
  Don't trust an answer that depends on a tool: check in code that the call succeeded, or make
  the decision without the model, as the log-triage app does with its `known_issue_status`
  field ([production page 3](../../docs/production/03-failures-and-backpressure.md)).

## In the other frameworks

- **PydanticAI** ([lesson 3](../../pydantic-ai/docs/03-tools.md)): argument validation errors
  go back to the model *with the error*, as a retry, so it can fix the call.
- **LangGraph** ([lesson 4](../../langgraph/docs/04-tools.md)): `ToolNode` can return the
  error text to the model as the tool message (`handle_tool_errors`); a `Literal` argument
  type constrains the values in the schema.

**Next:** [Lesson 5: The prebuilt ReAct agent](05-react-agent.md)
