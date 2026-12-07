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

This lesson needs a model that can call tools (`qwen3:4b` or larger locally, or an API model):

```bash
MODEL=ollama:qwen3:4b uv run python -m lessons.l12_tool_permissions
```

It hasn't been run against a real model for this page, because the machine it was written on had
no tool-capable model. Every path is covered by offline tests with a scripted model, so you know the
mechanics work:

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

## Try it

- Make `issue_refund` always require approval with `@agent.tool(requires_approval=True)`.
- Persist the paused run to a JSON file, exit, and resume it from a second script.

**Next:** [Lesson 13: Short-term memory](13-short-term-memory.md)
