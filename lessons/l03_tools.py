"""Lesson 3 - Tools.

Decorate a function with `@agent.tool_plain` and the model can call it.
The function's signature becomes the tool's JSON schema and its docstring
becomes the tool's description, so write both carefully.
"""

from pydantic_ai import Agent

from lessons.common import INVENTORY, get_model

agent = Agent(
    get_model(),
    instructions="You are a bookshop assistant. Use the tools to check the inventory; never guess.",
)


@agent.tool_plain
def list_books() -> list[str]:
    """List the ids of all the books in the shop."""
    return list(INVENTORY)


@agent.tool_plain
def check_stock(book_id: str) -> dict:
    """Return title, author, price and stock for a book.

    Args:
        book_id: the book id, as returned by list_books.
    """
    return INVENTORY.get(book_id.lower(), {"error": f"unknown book {book_id!r}"})


if __name__ == "__main__":
    result = agent.run_sync("Is Neuromancer available? If not, what else do you have?")
    print(result.output)

    # See what actually happened: every request, tool call and tool result.
    print("\n--- message trace ---")
    for msg in result.all_messages():
        for part in msg.parts:
            print(f"{type(part).__name__:>16}: {str(getattr(part, 'content', '') or getattr(part, 'args', ''))[:80]}")
