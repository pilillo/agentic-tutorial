"""Lesson 14 - Long-term memory: remembering users across sessions.

Short-term memory is the conversation. Long-term memory is what survives it.
PydanticAI has no built-in store, so this is a pattern you build:

  WRITE  After a session, an extractor agent pulls out durable facts
         (preferences, constraints), deduplicates them against what's
         stored, and saves them per user. It reads ONLY what the customer
         said: if it also read the assistant's replies, one hallucinated
         answer could become a permanent "fact" (memory poisoning).
  READ   At the start of each run, dynamic instructions load the user's
         facts: all of them for a small profile, or the most relevant
         ones (vector search) once the profile gets big.
  FORGET Users must be able to delete their data (store.delete_namespace).

Extraction and recall need no tool calls, so this runs on small local
models. Variant for tool-capable models: give the assistant a
`remember(fact)` tool so it can save things the moment the user asks.
Data is kept in memory.db; run with --reset to start over.
"""

import asyncio
import sys
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, ModelMessage, RunContext

from lessons.common import get_embedder, get_model, render_transcript, structured
from lessons.vectors import VectorStore

PROFILE_LIMIT = 20  # below this many facts, inject them all; above, retrieve the relevant ones
DUPLICATE_SCORE = 0.9


@dataclass
class MemoryDeps:
    user_id: str
    store: VectorStore


class Fact(BaseModel):
    text: str = Field(description="One durable fact about the customer, in the third person")
    category: Literal["preference", "dislike", "constraint", "personal"]


class Facts(BaseModel):
    facts: list[Fact]


extractor = Agent(
    get_model(),
    output_type=structured(Facts),
    instructions=(
        "Extract facts about the customer worth remembering for future visits: reading preferences, "
        "dislikes, constraints (budget, formats), people they buy for. Skip one-off details and anything "
        "sensitive (payment data, health, addresses). Return an empty list if nothing is worth keeping."
    ),
)

assistant = Agent(get_model(), deps_type=MemoryDeps)


@assistant.instructions
async def load_memories(ctx: RunContext[MemoryDeps]) -> str:
    store, user = ctx.deps.store, ctx.deps.user_id
    facts = store.all(user)
    if len(facts) > PROFILE_LIMIT:
        facts = await store.search(user, str(ctx.prompt), k=PROFILE_LIMIT)
    base = "You are a bookshop assistant. Keep answers short."
    if not facts:
        return base + " This is a new customer."
    notes = "\n".join(f"- {f.text}" for f in facts)
    return f"{base}\nWhat you remember about this customer from earlier visits:\n{notes}\nUse it naturally."


async def save_fact(deps: MemoryDeps, fact: Fact) -> bool:
    if await deps.store.search(deps.user_id, fact.text, k=1, min_score=DUPLICATE_SCORE):
        return False
    await deps.store.add(deps.user_id, [fact.text], [{"category": fact.category}])
    return True


async def end_of_session(messages: list[ModelMessage], deps: MemoryDeps) -> list[str]:
    said_by_customer = [line for line in render_transcript(messages).splitlines() if line.startswith("customer:")]
    if not said_by_customer:
        return []
    facts = (await extractor.run("\n".join(said_by_customer))).output.facts
    return [f.text for f in facts if await save_fact(deps, f)]


async def session(prompts: list[str], deps: MemoryDeps) -> None:
    history: list[ModelMessage] = []
    for p in prompts:
        result = await assistant.run(p, message_history=history, deps=deps)
        history = result.all_messages()
        print(f"> {p}\n  {result.output}")
    print("  [memory] saved:", await end_of_session(history, deps) or "nothing new")


async def main() -> None:
    store = VectorStore(get_embedder(), path="memory.db")
    deps = MemoryDeps(user_id="ada", store=store)
    if "--reset" in sys.argv:
        store.delete_namespace("ada")

    print("=== Session 1")
    await session(
        [
            "Hi! I mostly read hard science fiction, Greg Egan is my favourite.",
            "I only buy paperbacks, hardcovers hurt my wrists. And I can't stand fantasy.",
        ],
        deps,
    )
    print("\n=== Session 2 (new conversation, empty history)")
    await session(["What should I read next?"], deps)
    print("\nStored memories for ada:", *[f"- {h.text}" for h in store.all("ada")], sep="\n")


if __name__ == "__main__":
    asyncio.run(main())
