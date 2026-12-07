"""Lesson 15 - Retrieval (RAG) with citations you can check.

Answer questions from the shop's policies instead of the model's memory:
  1. Index: split the document into sections, embed them, store them.
  2. Retrieve: embed the question, fetch the closest sections.
  3. Answer: the model sees only those sections and must cite their ids.
  4. Verify: an output validator rejects citations that weren't retrieved,
     and "I don't know" is an allowed answer. This is a grounding guardrail.

This is "retrieve then answer": one retrieval up front, no tool calls, so
it works on small local models. The agentic variant gives the model a
`search_policies` tool so it can search several times; try adding it.
"""

import asyncio
import re
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_ai import Agent, ModelRetry, RunContext, UnexpectedModelBehavior

from lessons.common import get_embedder, get_model, structured
from lessons.vectors import Hit, VectorStore

POLICIES = Path(__file__).parent / "data" / "policies.md"


def split_sections(markdown: str) -> list[tuple[str, str]]:
    """Return (id, text) per '## ' section; the id is the slugified heading."""
    sections = []
    for block in markdown.split("## ")[1:]:
        heading, _, body = block.partition("\n")
        sections.append((re.sub(r"\W+", "-", heading.strip().lower()), f"{heading.strip()}: {body.strip()}"))
    return sections


async def build_index(store: VectorStore) -> None:
    sections = split_sections(POLICIES.read_text())
    await store.add("policies", [text for _, text in sections], [{"id": sid} for sid, _ in sections])


@dataclass
class RagDeps:
    store: VectorStore
    retrieved: list[Hit] = field(default_factory=list)


class Answer(BaseModel):
    answer: str
    citations: list[str] = Field(description="ids of the policy sections the answer is based on")
    found_in_policies: bool = Field(description="False if the sections don't contain the answer")


agent = Agent(
    get_model(),
    deps_type=RagDeps,
    output_type=structured(Answer),
    retries=2,
    instructions=(
        "Answer the customer's question using ONLY the policy sections provided. Cite the section ids. "
        "If the sections don't answer the question, say you don't know and set found_in_policies to false."
    ),
)


@agent.instructions
def provide_context(ctx: RunContext[RagDeps]) -> str:
    sections = "\n".join(f'<section id="{h.meta["id"]}">{h.text}</section>' for h in ctx.deps.retrieved)
    return f"Policy sections:\n{sections}"


@agent.output_validator
def check_citations(ctx: RunContext[RagDeps], answer: Answer) -> Answer:
    known = {h.meta["id"] for h in ctx.deps.retrieved}
    if unknown := [c for c in answer.citations if c not in known]:
        raise ModelRetry(f"Citations {unknown} are not among the provided sections {sorted(known)}.")
    if answer.found_in_policies and not answer.citations:
        raise ModelRetry("Cite at least one section id, or set found_in_policies to false.")
    return answer


async def ask(question: str, store: VectorStore, k: int = 3) -> tuple[Answer, list[Hit]]:
    """Return the answer and the retrieved sections.

    Keep the sections: when an answer is wrong, first check whether the right
    section was retrieved (a retrieval bug) or ignored (a generation bug).
    """
    deps = RagDeps(store=store, retrieved=await store.search("policies", question, k=k))
    fallback = Answer(
        answer="Sorry, I couldn't find a reliable answer. A colleague will follow up.",
        citations=[],
        found_in_policies=False,
    )
    try:
        answer = (await agent.run(question, deps=deps)).output
    except UnexpectedModelBehavior:
        # The model kept citing sections it wasn't given: degrade safely instead of guessing.
        return fallback, deps.retrieved
    # Never show an answer the model itself says isn't backed by the policies.
    return (answer if answer.found_in_policies else fallback), deps.retrieved


async def main() -> None:
    store = VectorStore(get_embedder())
    await build_index(store)
    for q in [
        "My book arrived with a torn cover, what do I do?",
        "How much is shipping for a 25 euro order?",
        "Can I pay with crypto?",  # not in the policies: should say so
    ]:
        a, hits = await ask(q, store)
        print(f"\n> {q}\n  {a.answer}")
        print(f"  retrieved: {[(h.meta['id'], round(h.score, 2)) for h in hits]}")
        print(f"  cited: {a.citations}  grounded: {a.found_in_policies}")


if __name__ == "__main__":
    asyncio.run(main())
