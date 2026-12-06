"""Shared helpers for the tutorial.

Every lesson picks its model from the MODEL environment variable, so you can
switch provider without touching the code:

    MODEL=anthropic:claude-sonnet-5-5   (default, needs ANTHROPIC_API_KEY)
    MODEL=openai:gpt-5                  (needs OPENAI_API_KEY)
    MODEL=test                          (offline, no key: PydanticAI's TestModel)
"""

import os

from dotenv import load_dotenv

load_dotenv()
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")  # keep tutorial output clean

DEFAULT_MODEL = "anthropic:claude-sonnet-5-5"

# A tiny fake "database" shared by the lessons.
INVENTORY: dict[str, dict] = {
    "dune": {"title": "Dune", "author": "Frank Herbert", "price": 12.5, "stock": 4},
    "neuromancer": {"title": "Neuromancer", "author": "William Gibson", "price": 9.9, "stock": 0},
    "foundation": {"title": "Foundation", "author": "Isaac Asimov", "price": 11.0, "stock": 7},
}


def get_model() -> str:
    # "test" is a built-in PydanticAI model: no network, fake but schema-valid answers.
    return os.getenv("MODEL", DEFAULT_MODEL)
