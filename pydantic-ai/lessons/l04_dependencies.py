"""Lesson 4 - Dependencies and RunContext.

Instead of global state, give the agent a `deps_type`. Each run receives a
`deps` object, which tools and dynamic instructions can read through
`RunContext`. This makes agents easy to test (swap the deps) and safe to
share across users.
"""

from dataclasses import dataclass

from pydantic_ai import Agent, RunContext

from lessons.common import INVENTORY, get_model


@dataclass
class ShopDeps:
    customer_name: str
    loyalty_discount: float  # e.g. 0.1 = 10%
    inventory: dict[str, dict]


agent = Agent(get_model(), deps_type=ShopDeps)


@agent.instructions
def personalise(ctx: RunContext[ShopDeps]) -> str:
    # Dynamic instructions are computed at run time from the deps.
    return (
        f"You are a bookshop assistant talking to {ctx.deps.customer_name}. "
        "Always quote prices with get_price, which already applies their discount."
    )


@agent.tool
def get_price(ctx: RunContext[ShopDeps], book_id: str) -> str:
    """Get the customer's discounted price for a book id (e.g. 'dune')."""
    book = ctx.deps.inventory.get(book_id.lower())
    if book is None:
        return f"Unknown book {book_id!r}. Known ids: {', '.join(ctx.deps.inventory)}"
    price = book["price"] * (1 - ctx.deps.loyalty_discount)
    return f"{book['title']}: {price:.2f} EUR (was {book['price']:.2f})"


if __name__ == "__main__":
    deps = ShopDeps(customer_name="Ada", loyalty_discount=0.15, inventory=INVENTORY)
    result = agent.run_sync("How much would Dune and Foundation cost me?", deps=deps)
    print(result.output)
