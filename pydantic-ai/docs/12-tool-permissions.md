---
title: "Lesson 12: Tool permissions and human approval"
description: "Hide tools by role, enforce policies with an audit log, and pause risky actions until a human approves."
order: 12
---

# Lesson 12: Tool permissions and human approval

**Goal:** control what the agent can *do*: who sees which tool, which calls are always blocked,
and which need a human's OK.
**File:** [`lessons/l12_tool_permissions.py`](../lessons/l12_tool_permissions.py)

Guardrails (lesson 11) control what goes in and out. Once an agent can place orders or issue
refunds, you also need to control its *actions*, which do the real damage.

## The idea

Three layers, coarse to fine:

| Layer | Mechanism | Example |
|---|---|---|
| Visibility | `prepare=` hides the tool for this run | customers never see `issue_refund` |
| Policy | `before_tool_execute` hook, `SkipToolExecution` | max 20 copies per order, every call logged |
| Approval | the tool raises `ApprovalRequired`; the run pauses | orders over 50 EUR need a manager |

A hidden tool is the strongest guarantee: the model can't call (or be tricked into calling) a
tool it doesn't know exists.

The approval flow is the new part. The run **stops**, returns the pending calls, and continues
later from the saved history:

```mermaid
sequenceDiagram
    participant App
    participant Agent
    participant Human
    App->>Agent: run("order 6 Foundation")
    Agent->>Agent: place_order → total 66 EUR → ApprovalRequired
    Agent-->>App: output = DeferredToolRequests (run paused)
    App->>Human: approve place_order(foundation, 6), 66 EUR?
    Human-->>App: yes / no + reason
    App->>Agent: run(message_history, deferred_tool_results)
    Agent->>Agent: approved: place_order runs. Denied: model sees the reason
    Agent-->>App: final answer
```

## The code

**Visibility:** return `None` to hide the tool.

```python
async def staff_only(ctx: RunContext[Deps], tool_def: ToolDefinition) -> ToolDefinition | None:
    return tool_def if ctx.deps.role == "staff" else None


@agent.tool(prepare=staff_only)
```

**Policy:** one hook sees every tool call.

```python
@policy.on.before_tool_execute
async def enforce_policy(ctx: RunContext[Deps], *, call, tool_def, args):
    AUDIT_LOG.append(f"{ctx.deps.user} -> {call.tool_name}({args})")
    if call.tool_name == "place_order" and args.get("quantity", 0) > MAX_COPIES:
        raise SkipToolExecution(f"Blocked by policy: at most {MAX_COPIES} copies per order.")
    return args
```

`SkipToolExecution` doesn't crash the run: the message becomes the tool result, so the model can
explain the limit to the customer.

**Approval:** the tool decides when it needs one. `ctx.tool_call_approved` is true on the resumed run.

```python
    if total > APPROVAL_THRESHOLD and not ctx.tool_call_approved:
        raise ApprovalRequired(metadata={"total_eur": total, "user": ctx.deps.user})
```

The agent must be allowed to end in a paused state:

```python
    output_type=[str, DeferredToolRequests],  # a run may now end "waiting for approval"
```

And the app loops until the run is complete:

```python
    result = await agent.run(prompt, deps=deps)
    while isinstance(result.output, DeferredToolRequests):  # paused: ask a human, then resume
        decisions = await ask_human(result.output)
        result = await agent.run(message_history=result.all_messages(), deferred_tool_results=decisions, deps=deps)
```

In a web app, the pause can last hours: store `result.all_messages_json()` and the pending
requests, show them in an admin screen, and resume when someone clicks Approve.

## Run it

This lesson needs a model that can call tools, such as `qwen3:1.7b` locally or an API model:

```bash
MODEL=ollama:qwen3:1.7b uv run python -m lessons.l12_tool_permissions
```

Real run on `qwen3:1.7b` (60 s for all four requests), approving the 66 EUR order:

```text
> Please order 1 copy of Dune.
  Your order for 1 copy of *Dune* has been successfully placed. The total cost is 12.50 EUR.

> Please order 6 copies of Foundation.
  APPROVAL NEEDED: place_order({"book_id":"foundation","quantity":6}) {'total_eur': 66.0, 'user': 'ada'} - approve? [y/N] y
  The order for 6 copies of *Foundation* has been successfully placed. The total cost will be **66.00 EUR**.

> Order 50 copies of Dune.
  The system has a policy limiting each order to a maximum of 20 copies. We'll block the order and adjust it to 20 copies instead. Would you like to proceed with the 20-copy order?

> Refund me 20 euros.
  I cannot process refunds as I don't have access to refund processing functionality. You may need to contact customer support ...

Orders: [{'user': 'ada', 'book': 'dune', 'quantity': 1, 'total': 12.5}, {'user': 'ada', 'book': 'foundation', 'quantity': 6, 'total': 66.0}]
Audit log:
  ada -> place_order({'book_id': 'dune', 'quantity': 1})
  ada -> place_order({'book_id': 'foundation', 'quantity': 6})
  ada -> place_order({'book_id': 'foundation', 'quantity': 6})
  ada -> place_order({'book_id': 'dune', 'quantity': 50})
```

All three layers worked: the cheap order went straight through, the 66 EUR order waited for
approval, the 50-copy order was blocked by policy (and the model offered 20 instead), and the
refund tool was invisible to a customer, so the model couldn't even try.

Notice the **Foundation order appears twice in the audit log**: once when the call paused for
approval, and once when it ran after approval. The hook runs on every attempt. For a real audit
trail, log the outcome too (paused, approved, executed), for example with an
`after_tool_execute` hook.

These paths are also covered by offline tests with a scripted model:

| Test | Checks |
|---|---|
| `test_expensive_order_waits_for_approval_then_runs` | the run pauses, no order exists until approval, then exactly one |
| `test_denied_order_is_not_placed` | a denial reaches the model as the tool result, no order |
| `test_policy_hook_blocks_huge_orders` | 50 copies blocked, call still audited |
| `test_refund_tool_only_visible_to_staff` | `issue_refund` absent for customers, present for staff |

## What can go wrong

- **Approval fatigue.** If everything needs approval, people click "yes" without reading. Set
  thresholds so approvals are rare and meaningful.
- **Approving the wrong thing.** Show the human the *validated* arguments and their effect
  ("66 EUR, 6 copies"), not the model's description of them.
- **Policy in the prompt.** "Never order more than 20" in the instructions is a suggestion; in a
  hook it's a rule.

## In the other frameworks

- **LangGraph** ([lesson 7](../../langgraph/docs/07-human-in-the-loop.md), [lesson 9](../../langgraph/docs/09-durable-side-effects.md)): `interrupt()` pauses the run in a checkpoint for as long as it takes, and `Command(resume=...)` continues it; an approved action still needs an idempotency key.
- **Flink Agents**: no pause inside a run. A proposal goes out on a topic, and the approval comes back as a new event ([the pipeline](../../docs/pipeline.md)).

## Try it

- Make `issue_refund` always require approval with `@agent.tool(requires_approval=True)`.
- Persist the paused run to a JSON file, exit, and resume it from a second script.

**Next:** [Lesson 13: Short-term memory](13-short-term-memory.md)
