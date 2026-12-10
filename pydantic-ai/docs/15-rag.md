---
title: "Lesson 15: Retrieval (RAG) with checked citations"
description: "Answer from your own documents, require citations, check them in code, and never show an unsourced answer."
order: 15
---

# Lesson 15: Retrieval (RAG) with checked citations

**Goal:** answer customers from the shop's policy document instead of the model's memory, and
prove where each answer came from.
**File:** [`lessons/l15_rag.py`](../lessons/l15_rag.py)
**Data:** [`lessons/data/policies.md`](../lessons/data/policies.md)

## The idea

```mermaid
flowchart LR
    D[policies.md] -->|split + embed, once| V[(Vector store)]
    Q[Question] -->|embed| V
    V -->|top 3 sections| A[Agent]
    A --> R{Citations valid?}
    R -->|no| A
    R -->|yes| G{Grounded?}
    G -->|no| F[Safe fallback answer]
    G -->|yes| OUT[Answer + citations]
```

1. **Index:** split the document into sections, embed each one, store them.
2. **Retrieve:** embed the question, take the 3 closest sections.
3. **Answer:** the model sees only those sections, with ids, and must cite the ids it used.
4. **Verify:** reject citations that weren't retrieved, and never show an answer the model itself
   marks as not found in the policies.

This is "retrieve then answer": one search, no tool calls, so it runs on small models. The
*agentic* variant gives the model a search tool so it can search again (an exercise below).

## The code

The answer format makes grounding explicit, and "I don't know" a valid answer:

```python
class Answer(BaseModel):
    answer: str
    citations: list[str] = Field(description="ids of the policy sections the answer is based on")
    found_in_policies: bool = Field(description="False if the sections don't contain the answer")
```

The retrieved sections go into the instructions, wrapped in tags with their ids:

```python
@agent.instructions
def provide_context(ctx: RunContext[RagDeps]) -> str:
    sections = "\n".join(f'<section id="{h.meta["id"]}">{h.text}</section>' for h in ctx.deps.retrieved)
```

Citations are checked in code. An invented section id triggers a retry:

```python
    known = {h.meta["id"] for h in ctx.deps.retrieved}
    if unknown := [c for c in answer.citations if c not in known]:
        raise ModelRetry(f"Citations {unknown} are not among the provided sections {sorted(known)}.")
```

And the app decides what the user sees: only grounded answers.

```python
    # Never show an answer the model itself says isn't backed by the policies.
    return (answer if answer.found_in_policies else fallback), deps.retrieved
```

`ask()` also returns the retrieved sections. That's the key to debugging RAG, as the next
section shows.

## Run it

Two real runs on `qwen2.5-coder:1.5b-instruct`, same questions, same retrieval.

**Run 1:**

```text
> My book arrived with a torn cover, what do I do?
  I don't know
  cited: []  grounded: False

> How much is shipping for a 25 euro order?
  4.90 EUR
  cited: ['shipping']  grounded: True
```

**Run 2** (with the retrieved sections printed):

```text
> My book arrived with a torn cover, what do I do?
  You can send a photo to support within 7 days and we ship a replacement at no cost. You keep the damaged copy; there is no need to return it.
  retrieved: [('damaged-items', 0.77), ('returns', 0.66), ('preorders', 0.6)]
  cited: ['damaged-items']  grounded: True

> How much is shipping for a 25 euro order?
  Sorry, I couldn't find a reliable answer. A colleague will follow up.
  retrieved: [('shipping', 0.76), ('gift-wrapping', 0.61), ('loyalty-programme', 0.58)]
  cited: []  grounded: False

> Can I pay with crypto?
  No
  retrieved: [('loyalty-programme', 0.49), ('preorders', 0.47), ('shipping', 0.41)]
  cited: ['shipping']  grounded: False
```

## What can go wrong: and how to tell where

When a RAG answer is wrong, first ask: **did retrieval find the right section?**

- Torn cover in run 1: `damaged-items` was retrieved first (score 0.77), yet the model said
  "I don't know". **Generation failure**: a bigger model or a clearer prompt helps; better search won't.
- Crypto: the best score is only 0.49 and no section is about payment. **Nothing to find**, and the
  right answer is "I don't know".
- Crypto, run 2, shows why the last check exists: the model answered "No" while admitting it wasn't
  in the policies. That's an invented policy. That run was made before the "only show grounded
  answers" rule was added; now the user gets the safe fallback instead.

Two more things to know:

- **Scores tell you a lot.** Here relevant sections score above about 0.7, irrelevant ones below
  0.5. A threshold (`min_score`) can skip the LLM entirely when nothing relevant exists.
- **Chunking matters.** One section per heading works for a short policy document. Long documents
  need smaller chunks with some overlap, and the chunk size affects quality more than the model does.

## Where this lesson stops

The lesson's retrieval is the simplest that works for one short document: one chunk per heading,
vector search only, the top 3 sections as they come. Real collections need more, roughly in this
order of payoff:

- **A chunking strategy.** Split long documents by their structure (headings, paragraphs), with
  some overlap, and keep each chunk's source and position as metadata. A common refinement indexes
  small chunks for precise matching but passes the larger section around them to the model.
- **Hybrid search.** Embeddings find text that *means* the same; they are weak on exact tokens:
  incident ids, error codes, product names, version numbers. A keyword index (BM25) finds those.
  Run both and merge the rankings, for example with reciprocal rank fusion
  ([Cormack et al., 2009](https://dl.acm.org/doi/10.1145/1571941.1572114)).
- **Reranking.** Retrieve more candidates than you need (say 20), then let a reranker, a model
  that scores each question-passage pair together, keep the best few. It is slower per pair, and
  much better at the final order than vector similarity.
- **Filters and freshness.** Restrict the search by metadata (service, date, permissions) before
  ranking, and re-index documents when they change, or old policies keep answering.
- **Evaluate retrieval on its own.** Label which section answers each question, and measure how
  often it is among the top k (recall at k) separately from the answer's quality. The diagnosis
  above (did retrieval find the right section?) is that measurement done by hand; with a labelled
  set it becomes a number you can track, as the [evaluation chapters](../../docs/evaluation/02-error-analysis.md)
  do for answers.

[Lesson 17](17-oncall.md) takes a different route that suits structured records: retrieval as a
tool the agent calls, by id, as many times as it needs, instead of one search before the model.

## In the other frameworks

- **LangGraph**: no lesson of its own; retrieval is a node that calls a retriever and writes the passages into the state.
- **Flink Agents** ([lesson 8](../../flink-agents/docs/08-retrieval.md)): an embedding model, a Chroma vector store and the built-in retrieval action: runbooks for each log line.

## Try it

- Add `min_score=0.6` to the search and answer "I don't know" without calling the model when
  nothing passes.
- Make it agentic: add a `search_policies(query)` tool that appends to `ctx.deps.retrieved`, so the
  citation check keeps working. (Needs a tool-capable model.)
- Add a section on payment methods to `policies.md` and rerun the crypto question.

**Next:** [Lesson 16: Evals](16-evals.md)
