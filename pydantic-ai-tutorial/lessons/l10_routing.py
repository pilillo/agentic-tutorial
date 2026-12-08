"""Lesson 10 - Routing: classify first, then hand off.

Give `output_type` a list of models and the LLM must pick exactly one. Each
model's docstring tells the LLM when to choose it. Your code then dispatches
with a plain `match`: to a specialist agent, or to deterministic code when
no LLM is needed at all (cheaper, testable, can't hallucinate).

The router does a small, well-defined job, so it's the place to use your
cheapest/fastest model. It works fine on a 1.5B local model.
"""

from pydantic import BaseModel, Field
from pydantic_ai import Agent

from lessons.common import INVENTORY, get_model, structured


class OrderIntent(BaseModel):
    """The customer wants to buy one or more books."""

    titles: list[str]


class RefundIntent(BaseModel):
    """The customer wants their money back or a replacement for something they bought."""

    reason: str
    order_reference: str | None = None


class QuestionIntent(BaseModel):
    """A general question about books, the shop or its policies."""

    question: str


class Escalate(BaseModel):
    """An angry or abusive customer, a legal threat, or anything a bot should not handle."""

    reason: str
    urgency: int = Field(ge=1, le=3)


Intent = OrderIntent | RefundIntent | QuestionIntent | Escalate

router = Agent(
    get_model(),
    output_type=structured([OrderIntent, RefundIntent, QuestionIntent, Escalate]),
    instructions="Classify the customer's message into exactly one of the available categories.",
)

question_agent = Agent(get_model(), instructions="You are a helpful bookshop assistant. Answer briefly.")


async def handle(message: str) -> tuple[str, str]:
    """Return (route name, reply)."""
    intent: Intent = (await router.run(message)).output
    match intent:
        case OrderIntent(titles=titles):
            # Deterministic code: no second LLM call needed.
            found = [INVENTORY[t.lower()]["title"] for t in titles if t.lower() in INVENTORY]
            reply = f"Added to your basket: {', '.join(found)}" if found else "Sorry, we don't carry those."
        case RefundIntent(reason=reason):
            reply = f"Refund request logged ({reason}). You'll get an email within 24h."
        case QuestionIntent(question=q):
            reply = (await question_agent.run(q)).output
        case Escalate(urgency=u):
            reply = f"I've passed this to a human colleague (priority {u})."
    return type(intent).__name__, reply


if __name__ == "__main__":
    import asyncio

    messages = [
        "Can I get Dune and Foundation please?",
        "The copy of Neuromancer I received has pages missing, I want my money back.",
        "Do you think Hyperion is a good starting point for space opera?",
        "This is the THIRD time my order is late. I'm calling my lawyer.",
    ]

    async def main():
        for m in messages:
            route, reply = await handle(m)
            print(f"\n> {m}\n[{route}] {reply}")

    asyncio.run(main())
