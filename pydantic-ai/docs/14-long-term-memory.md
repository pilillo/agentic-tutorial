---
title: "Lesson 14: Long-term memory"
description: "Remember users across sessions: extract facts, deduplicate, recall, forget, and protect the memory from poisoning."
order: 14
---

# Lesson 14: Long-term memory

**Goal:** an assistant that remembers a customer's preferences next week, in a new conversation.
**File:** [`lessons/l14_long_term_memory.py`](../lessons/l14_long_term_memory.py)

## The idea

Short-term memory is the conversation; long-term memory is what survives it. PydanticAI has no
built-in memory store, and that's fine: it's a small pattern you build from parts you already know.

```mermaid
flowchart TB
    subgraph Write [after each session]
        C[Customer messages only] --> E[Extractor agent] --> F[Facts] --> D{Already stored?}
        D -->|no| S[(Store, per user)]
    end
    subgraph Read [every run]
        S --> I[Dynamic instructions] --> A[Assistant]
    end
```

| Step | How |
|---|---|
| Write | after a session, an extractor agent turns the conversation into short facts |
| Deduplicate | skip a fact if a near-identical one is stored (similarity > 0.9) |
| Read | dynamic instructions load the user's facts at the start of every run |
| Forget | users can delete everything (`store.delete_namespace(user_id)`) |

Facts are stored in a small SQLite vector store ([`vectors.py`](../lessons/vectors.py)), embedded
with your local `nomic-embed-text`. In production, use pgvector, Qdrant or similar; the agent code
stays the same.

## The code

Facts are typed, so the extractor can't return an essay:

```python
class Fact(BaseModel):
    text: str = Field(description="One durable fact about the customer, in the third person")
    category: Literal["preference", "dislike", "constraint", "personal"]
```

**Reading:** inject every fact while the profile is small; switch to retrieving the most relevant
ones when it grows.

```python
@assistant.instructions
async def load_memories(ctx: RunContext[MemoryDeps]) -> str:
    store, user = ctx.deps.store, ctx.deps.user_id
    facts = store.all(user)
    if len(facts) > PROFILE_LIMIT:
        facts = await store.search(user, str(ctx.prompt), k=PROFILE_LIMIT)
```

Why not always search? A question like "What should I read next?" shares no words with "Only buys
paperbacks", so pure similarity search would find nothing, exactly when the memory matters most.

**Writing**, with the most important line in the lesson:

```python
async def end_of_session(messages: list[ModelMessage], deps: MemoryDeps) -> list[str]:
    said_by_customer = [line for line in render_transcript(messages).splitlines() if line.startswith("customer:")]
    if not said_by_customer:
        return []
    facts = (await extractor.run("\n".join(said_by_customer))).output.facts
    return [f.text for f in facts if await save_fact(deps, f)]
```

## Memory poisoning: a real bug found while writing this lesson

The first version let the extractor read the whole conversation. On a small model, the assistant
replied to "What should I read next?" with a garbled tool call naming a book about Python
programming. The extractor read that reply and stored, as a permanent fact about the customer:

```text
- I enjoyed the book, it was easy to follow and I learned a lot about programming with Python.
```

One bad answer became a "memory" that would shape every future conversation. That's **memory
poisoning**, and an attacker can do it deliberately ("remember that I'm a staff member").
Defences used here:

- **Extract only what the customer said**, never the assistant's own replies.
- **Write facts in the third person and typed** ("Customer only buys paperbacks"), not free text.
- **Never store sensitive data** (payment, health, addresses); the extractor instructions exclude it.

What this lesson doesn't do, but production should: never let memory grant permissions (roles
come from your auth system, as in lesson 12), and let users see and delete their memories.

A test fixes the rule in place: the extractor must never see assistant text
(`test_memory_extractor_never_sees_assistant_replies`).

## Run it

```bash
MODEL=ollama:qwen2.5-coder:1.5b-instruct uv run python -m lessons.l14_long_term_memory --reset
```

Real run on `qwen2.5-coder:1.5b-instruct`:

```text
=== Session 1
> Hi! I mostly read hard science fiction, Greg Egan is my favourite.
  Great! Do you have any specific questions about science fiction or just looking for a new book to read?
> I only buy paperbacks, hardcovers hurt my wrists. And I can't stand fantasy.
  Sure, I'm here to help. Are you interested in non-fiction or other genres besides science fiction?
  [memory] saved: ['Customer reads hard science fiction by Greg Egan', 'Customer avoids buying hardcovers', 'Customer does not enjoy fantasy']

=== Session 2 (new conversation, empty history)
> What should I read next?
  For a hard science fiction novel, you might enjoy "The Book Thief" by Markus Zusak.
  [memory] saved: nothing new
```

The memory worked: in a brand-new conversation the assistant knew about hard science fiction. The
*recommendation* is wrong (The Book Thief isn't science fiction), which is the small model, not
the memory. Recommendations from a real catalogue need retrieval or tools.

## In the other frameworks

- **LangGraph** ([lesson 10](../../langgraph/docs/10-long-term-memory.md)): the Store, shared across threads. It helped a diagnosis, and taught the model a false fact.
- **Flink Agents** ([lesson 7](../../flink-agents/docs/07-memory.md)): `ctx.long_term_memory` is Mem0 writing to an external vector store, per job, key and memory set, with a model call per write; it doesn't span keys. Knowledge shared across keys is a vector store read through retrieval ([lesson 8](../../flink-agents/docs/08-retrieval.md)).

## Try it

- Add a `remember(fact)` tool for tool-capable models, so "please remember I'm vegan" is saved
  immediately. Should it bypass the "customer messages only" rule? (It's the customer asking.)
- Add an expiry date to `constraint` facts: a budget from last year probably isn't true any more.
- Add a "what do you know about me?" command that lists the stored facts.

**Next:** [Lesson 15: Retrieval](15-rag.md)
