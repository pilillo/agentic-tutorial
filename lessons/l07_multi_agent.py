"""Lesson 7 - Multiple agents (delegation).

One agent can call another from inside a tool. Here a front-desk agent
delegates to a specialist reviewer. Passing `usage=ctx.usage` makes token
usage from the sub-agent count towards the parent run, so `usage_limits`
caps the whole thing.
"""

from pydantic import BaseModel
from pydantic_ai import Agent, RunContext, UsageLimits

from lessons.common import get_model


class Review(BaseModel):
    rating: int  # 1-5
    summary: str


critic = Agent(
    get_model(),
    output_type=Review,
    instructions="You are a sharp literary critic. Rate books 1-5 and summarise in one sentence.",
)

front_desk = Agent(
    get_model(),
    instructions="You are a bookshop assistant. When asked for opinions, ask the critic.",
)


@front_desk.tool
async def ask_critic(ctx: RunContext[None], book_title: str) -> Review:
    """Get a professional review of a book."""
    result = await critic.run(f"Review: {book_title}", usage=ctx.usage)
    return result.output


if __name__ == "__main__":
    result = front_desk.run_sync(
        "Should I read Dune or Neuromancer first? What do the critics say?",
        usage_limits=UsageLimits(request_limit=10),
    )
    print(result.output)
    print("\nTotal usage (both agents):", result.usage)
