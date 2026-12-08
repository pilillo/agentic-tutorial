"""Lesson 2 - Structured output.

Pass a Pydantic model as `output_type` and the agent returns a validated
object instead of free text. If the model returns something invalid,
PydanticAI sends the validation error back to it and asks it to try again.
"""

from pydantic import BaseModel, Field
from pydantic_ai import Agent

from lessons.common import get_model, structured


class BookRecommendation(BaseModel):
    title: str
    author: str
    year: int = Field(description="Year of first publication")
    reasons: list[str] = Field(description="Two or three short reasons to read it")


agent = Agent(
    get_model(),
    output_type=structured(BookRecommendation),
    instructions="You recommend books.",
)

if __name__ == "__main__":
    result = agent.run_sync("A cyberpunk novel for someone who loved The Matrix.")
    rec = result.output  # a BookRecommendation instance, fully typed
    print(f"{rec.title} by {rec.author} ({rec.year})")
    for r in rec.reasons:
        print(" -", r)
