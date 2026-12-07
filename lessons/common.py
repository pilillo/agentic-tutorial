"""Shared helpers for the tutorial.

Every lesson picks its model from the MODEL environment variable, so you can
switch provider without touching the code:

    MODEL=anthropic:claude-sonnet-5-5   (default, needs ANTHROPIC_API_KEY)
    MODEL=openai:gpt-5                  (needs OPENAI_API_KEY)
    MODEL=ollama:qwen3:4b               (local, free; any model you've pulled)
    MODEL=test                          (offline, no key: PydanticAI's TestModel)

Embeddings (lessons 14-15) use EMBED_MODEL, by default your local Ollama
`nomic-embed-text`. With MODEL=test a keyword-based embedder is used instead.
"""

import os

from dotenv import load_dotenv
from pydantic_ai import ModelMessage, ModelRequest, ModelResponse, NativeOutput, TextPart, UserPromptPart

load_dotenv()
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")  # keep tutorial output clean
os.environ.setdefault("OLLAMA_BASE_URL", "http://localhost:11434/v1")

DEFAULT_MODEL = "anthropic:claude-sonnet-5-5"
DEFAULT_EMBED_MODEL = "ollama:nomic-embed-text"

# A tiny fake "database" shared by the lessons.
INVENTORY: dict[str, dict] = {
    "dune": {"title": "Dune", "author": "Frank Herbert", "price": 12.5, "stock": 4},
    "neuromancer": {"title": "Neuromancer", "author": "William Gibson", "price": 9.9, "stock": 0},
    "foundation": {"title": "Foundation", "author": "Isaac Asimov", "price": 11.0, "stock": 7},
}


def get_model() -> str:
    # "test" is a built-in PydanticAI model: no network, fake but schema-valid answers.
    return os.getenv("MODEL", DEFAULT_MODEL)


def structured(output_type):
    """Wrap an output type so it also works on small local models.

    By default PydanticAI asks for structured output through a tool call, which
    small Ollama models can't do reliably. NativeOutput uses Ollama's own
    constrained JSON generation instead, which even a 1.5B model gets right.
    """
    return NativeOutput(output_type) if get_model().startswith("ollama:") else output_type


def get_embedder():
    from lessons.vectors import KeywordEmbedder  # local import: avoids a cycle

    if get_model() == "test" or os.getenv("EMBED_MODEL") == "keyword":
        return KeywordEmbedder()
    from pydantic_ai import Embedder

    return Embedder(os.getenv("EMBED_MODEL", DEFAULT_EMBED_MODEL))


def render_transcript(messages: list[ModelMessage]) -> str:
    """Flatten a message history into plain 'customer:/assistant:' text.

    Handy when feeding a conversation to another agent (summariser, memory
    extractor): plain text avoids sending tool-call parts to an agent that
    doesn't have those tools.
    """
    lines = []
    for msg in messages:
        for part in msg.parts:
            if isinstance(msg, ModelRequest) and isinstance(part, UserPromptPart) and isinstance(part.content, str):
                lines.append(f"customer: {part.content}")
            elif isinstance(msg, ModelResponse) and isinstance(part, TextPart):
                lines.append(f"assistant: {part.content}")
    return "\n".join(lines)
