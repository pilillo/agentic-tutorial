"""Lesson 5 - Self-correction with ModelRetry and output validators.

Raising `ModelRetry` (from a tool or an output validator) sends your
message back to the model and lets it try again, up to `retries` times.
This is how you enforce business rules the schema alone can't express.
"""

from pydantic import BaseModel
from pydantic_ai import Agent, ModelRetry, RunContext, UnexpectedModelBehavior

from lessons.common import INVENTORY, get_model, structured


class Order(BaseModel):
    book_id: str
    quantity: int


agent = Agent(
    get_model(),
    output_type=structured(Order),
    retries=3,
    instructions=f"Turn the customer's request into an order. Valid book ids: {', '.join(INVENTORY)}.",
)


@agent.output_validator
def check_order(ctx: RunContext[None], order: Order) -> Order:
    book = INVENTORY.get(order.book_id)
    if book is None:
        raise ModelRetry(f"{order.book_id!r} is not a valid id; use one of {list(INVENTORY)}")
    if order.quantity < 1:
        raise ModelRetry("quantity must be at least 1")
    if order.quantity > book["stock"]:
        raise ModelRetry(
            f"only {book['stock']} copies of {book['title']} in stock; "
            "order the maximum available instead"
        )
    return order


if __name__ == "__main__":
    try:
        result = agent.run_sync("I'd like ten copies of Asimov's Foundation please")
    except UnexpectedModelBehavior as e:
        # Raised when the model still fails validation after `retries` attempts.
        # (Always happens with MODEL=test: TestModel can't read error messages.)
        print("Gave up:", e)
    else:
        print(result.output)  # quantity is capped at the 7 in stock
        print("Model requests made:", result.usage.requests)
