"""Lesson 1 - Your first agent.

An Agent bundles a model + instructions. `run_sync` sends a prompt and
returns a result whose `.output` is the model's answer.
"""

from pydantic_ai import Agent

from lessons.common import get_model

agent = Agent(
    get_model(),
    instructions="You are a friendly bookshop assistant. Answer in one or two sentences.",
)

if __name__ == "__main__":
    result = agent.run_sync("Recommend a classic science-fiction novel.")
    print(result.output)
    print("\nUsage:", result.usage)
