"""Production helpers used by the repository's production guides (docs/production at the root).

    uv run python -m lessons.production                          # real model (MODEL)
    MODEL=test uv run python -m lessons.production                # offline

A support-ticket triage agent whose every answer is stamped with what produced it: the
model the provider reports, a version of the instructions, and the tokens used
(docs/production/01-change-and-replay.md).
"""

import hashlib
from typing import Literal

from pydantic import BaseModel
from pydantic_ai import Agent

from lessons.common import get_model, structured

INSTRUCTIONS = (
    "You triage customer messages for a bookshop. Answer urgent when the customer reports "
    "a payment problem, a legal threat or a safety issue; otherwise answer normal."
)
PROMPT_VERSION = hashlib.sha256(INSTRUCTIONS.encode()).hexdigest()[:12]


class Triage(BaseModel):
    priority: Literal["urgent", "normal"]
    reason: str


triage_agent = Agent(get_model(), output_type=structured(Triage), instructions=INSTRUCTIONS)


async def stamped_triage(message: str) -> dict:
    """The answer, plus what produced it: store this, not just the answer."""
    result = await triage_agent.run(message)
    return {
        "triage": result.output.model_dump(),
        "prompt_version": PROMPT_VERSION,
        "model": result.response.model_name,
        "input_tokens": result.usage.input_tokens,
        "output_tokens": result.usage.output_tokens,
    }


if __name__ == "__main__":
    import asyncio

    print(asyncio.run(stamped_triage("I was charged twice for the same order!")))
