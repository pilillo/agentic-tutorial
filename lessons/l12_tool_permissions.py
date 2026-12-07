"""Lesson 12 - Tool permissions and human-in-the-loop approval.

Three layers, from coarse to fine:
  1. Visibility: `prepare=` hides a tool from users who may not use it. The
     model can't call (or be tricked into calling) a tool it never sees.
  2. Policy: a `before_tool_execute` hook enforces hard limits and keeps an
     audit log. `SkipToolExecution(msg)` cancels the call; the model gets
     `msg` as the tool result and can explain it to the user.
  3. Approval: a tool raises `ApprovalRequired`. The run *stops* and returns
     `DeferredToolRequests`. A human decides, and you resume the run with
     `DeferredToolResults`. In a web app you'd save `result.all_messages()`
     (see ModelMessagesTypeAdapter) and resume hours later.

Needs a model with tool calling (an API model, or e.g. ollama:qwen3:4b).
"""

import asyncio
from dataclasses import dataclass
from typing import Literal

from pydantic_ai import (
    Agent,
    ApprovalRequired,
    DeferredToolRequests,
    DeferredToolResults,
    RunContext,
    SkipToolExecution,
    ToolDefinition,
    ToolDenied,
)
from pydantic_ai.capabilities import Hooks

from lessons.common import INVENTORY, get_model

APPROVAL_THRESHOLD = 50.0  # EUR
MAX_COPIES = 20
AUDIT_LOG: list[str] = []
ORDERS: list[dict] = []


@dataclass
class Deps:
    user: str
    role: Literal["customer", "staff"]


policy = Hooks()


@policy.on.before_tool_execute
async def enforce_policy(ctx: RunContext[Deps], *, call, tool_def, args):
    AUDIT_LOG.append(f"{ctx.deps.user} -> {call.tool_name}({args})")
    if call.tool_name == "place_order" and args.get("quantity", 0) > MAX_COPIES:
        raise SkipToolExecution(f"Blocked by policy: at most {MAX_COPIES} copies per order.")
    return args


agent = Agent(
    get_model(),
    deps_type=Deps,
    output_type=[str, DeferredToolRequests],  # a run may now end "waiting for approval"
    capabilities=[policy],
    instructions="You are a bookshop assistant. Use the tools; book ids are lowercase titles.",
)


@agent.tool_plain
def search_catalog(query: str) -> list[dict]:
    """Search the catalog by title or author."""
    q = query.lower()
    return [{"id": k, **v} for k, v in INVENTORY.items() if q in v["title"].lower() or q in v["author"].lower()]


@agent.tool
def place_order(ctx: RunContext[Deps], book_id: str, quantity: int) -> str:
    """Order copies of a book for the current user."""
    book = INVENTORY.get(book_id)
    if book is None:
        return f"Unknown book id {book_id!r}"
    total = book["price"] * quantity
    if total > APPROVAL_THRESHOLD and not ctx.tool_call_approved:
        raise ApprovalRequired(metadata={"total_eur": total, "user": ctx.deps.user})
    ORDERS.append({"user": ctx.deps.user, "book": book_id, "quantity": quantity, "total": total})
    return f"Order placed: {quantity} x {book['title']} = {total:.2f} EUR"


async def staff_only(ctx: RunContext[Deps], tool_def: ToolDefinition) -> ToolDefinition | None:
    return tool_def if ctx.deps.role == "staff" else None


@agent.tool(prepare=staff_only)
def issue_refund(ctx: RunContext[Deps], user: str, amount: float) -> str:
    """Refund a customer (staff only)."""
    return f"Refunded {amount:.2f} EUR to {user}"


async def ask_human(requests: DeferredToolRequests) -> DeferredToolResults:
    decisions = {}
    for call in requests.approvals:
        meta = requests.metadata.get(call.tool_call_id, {})
        answer = input(f"  APPROVAL NEEDED: {call.tool_name}({call.args}) {meta} - approve? [y/N] ")
        decisions[call.tool_call_id] = (
            True if answer.strip().lower() == "y" else ToolDenied("The order was declined by a manager.")
        )
    return DeferredToolResults(approvals=decisions)


async def chat(prompt: str, deps: Deps) -> str:
    result = await agent.run(prompt, deps=deps)
    while isinstance(result.output, DeferredToolRequests):  # paused: ask a human, then resume
        decisions = await ask_human(result.output)
        result = await agent.run(message_history=result.all_messages(), deferred_tool_results=decisions, deps=deps)
    return result.output


if __name__ == "__main__":
    ada = Deps(user="ada", role="customer")
    for prompt in [
        "Please order 1 copy of Dune.",  # 12.50 EUR: no approval needed
        "Please order 6 copies of Foundation.",  # 66 EUR: needs approval
        "Order 50 copies of Dune.",  # blocked by policy
        "Refund me 20 euros.",  # customer can't see issue_refund
    ]:
        print(f"\n> {prompt}")
        print(" ", asyncio.run(chat(prompt, ada)))
    print("\nOrders:", ORDERS)
    print("Audit log:", *AUDIT_LOG, sep="\n  ")
