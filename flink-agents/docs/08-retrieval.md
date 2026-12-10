---
title: "Lesson 8: Retrieval"
description: "Embedding model, Chroma vector store and the built-in retrieval action: runbooks for each log line."
order: 8
---

# Lesson 8: Retrieval

**Goal:** find the right runbook for each log line, and answer from it.
**File:** [`l08_retrieval.py`](../python/src/flink_lessons/l08_retrieval.py) (needs
`ollama pull nomic-embed-text`)

## The idea

Three more resources: an **embedding connection** (Ollama), an **embedding setup** (which
model) and a **vector store** (Chroma) that uses it. An action sends a
`ContextRetrievalRequestEvent`; the **built-in retrieval action** embeds the query, searches
the store and answers with a `ContextRetrievalResponseEvent` carrying the documents.

The store is filled before the job starts, from the driver. Chroma persists to a directory,
because the agent's Python runs inside the Flink JVM, not in the driver's process.

## The code

<!-- excerpt: ../python/src/flink_lessons/l08_retrieval.py#load_runbooks,RunbookAgent.runbooks,RunbookAgent.search,RunbookAgent.ask -->
```python
def load_runbooks() -> None:
    shutil.rmtree(CHROMA_DIR, ignore_errors=True)
    embedder = OllamaEmbeddingModelConnection(base_url=setting("OLLAMA_BASE_URL"))
    collection = chromadb.PersistentClient(path=CHROMA_DIR).get_or_create_collection("runbooks")
    collection.upsert(
        ids=list(RUNBOOKS),
        documents=list(RUNBOOKS.values()),
        embeddings=[embedder.embed(text, model=EMBED_MODEL) for text in RUNBOOKS.values()],
    )


@vector_store
@staticmethod
def runbooks() -> ResourceDescriptor:
    return ResourceDescriptor(
        clazz=ResourceName.VectorStore.CHROMA_VECTOR_STORE, embedding_model="embedder", collection="runbooks", persist_directory=CHROMA_DIR
    )


@action(InputEvent.EVENT_TYPE)
@staticmethod
def search(event: Event, ctx: RunnerContext) -> None:
    record = InputEvent.from_event(event).input
    ctx.sensory_memory.set("record", {"id": record["id"], "source": record["source"], "message": record["message"]})
    ctx.send_event(ContextRetrievalRequestEvent(query=f"{record['source']}: {record['message']}", vector_store="runbooks", max_results=2))


@action(ContextRetrievalResponseEvent.EVENT_TYPE)
@staticmethod
def ask(event: Event, ctx: RunnerContext) -> None:
    documents = ContextRetrievalResponseEvent.from_event(event).documents
    record = ctx.sensory_memory.get("record")
    ctx.sensory_memory.set("retrieved", [doc.id for doc in documents])
    runbook_text = "\n".join(f"[{doc.id}] {doc.content}" for doc in documents)
    question = (
        f"Runbooks:\n{runbook_text}\n\nLog line from {record['source']}: {record['message']}\n"
        "Using only the runbooks, say in one sentence what to do, citing the runbook id."
    )
    ctx.send_event(ChatRequestEvent(model="advisor", messages=[ChatMessage.user(question)]))
```

## Run it

```text
model: qwen3:1.7b, embeddings: nomic-embed-text
--- job finished: 6 inputs, 6 outputs, 25s
{'id': 'r1', 'retrieved': ['rb-payments', 'rb-auth'], 'advice': 'In the payments-api instance, a card decline with a psp gateway timeout occurred during a background refresh, and no action is required, as specified in runbook [rb-payments].'}
{'id': 'r2', 'retrieved': ['rb-search', 'rb-auth'], 'advice': 'Runbook ID [rb-search] should be used to address the issue of slow queries during the nightly index rebuild, as no action is required.'}
{'id': 'r3', 'retrieved': ['rb-orders-oom', 'rb-orders-db'], 'advice': 'Use the runbook [rb-orders-oom] to roll back the last deploy due to the OutOfMemoryError in OrderExporter.'}
{'id': 'r4', 'retrieved': ['rb-auth', 'rb-payments'], 'advice': 'Use the runbook [rb-auth] auth: expired JWT warnings after mobile background refresh are expected to monitor and log the warning, as no action is required.'}
{'id': 'r5', 'retrieved': ['rb-orders-db', 'rb-payments'], 'advice': 'Use the runbook [rb-orders-db] to fail over to the postgres-replica instance due to the connection refused error.'}
{'id': 'r6', 'retrieved': ['rb-payments', 'rb-orders-db'], 'advice': 'Refer to runbook [rb-payments] for handling card declines with psp gateway timeouts, as no action is required.'}
```

Retrieval put the right runbook first for every line, and the model cited it each time.

## What can go wrong

- **The nearest runbook isn't necessarily a relevant one.** r6 is a *capture* failure;
  the nearest runbook is the payments one about gateway timeouts, which says "No action", and
  the model passed that on. There's no runbook for capture failures, and nothing said so.
  A similarity threshold, or a check that the runbook names the symptom, would catch it.
- **Second-ranked documents leak in.** r1's advice mentions "a background refresh", from the
  auth runbook ranked second. Retrieve fewer, or label each document clearly in the prompt.
- **Long-term memory uses the same machinery, with a different scope.** `ctx.long_term_memory`
  (Mem0) writes to a vector store too, but only per job and key ([lesson 7](07-memory.md#long-term-memory)):
  knowledge every key should see belongs in a store like this lesson's. Both share the risks of
  LangGraph's Store ([its lesson 10](../../langgraph/docs/10-long-term-memory.md)): what gets
  written is what later runs believe.

## In the other frameworks

- **PydanticAI** ([lesson 15](../../pydantic-ai/docs/15-rag.md)): you call an embedder and a
  store from a tool or instructions; an output validator checks the citations.
- **LangGraph**: retrieval is a node or a tool; the Store can have an embedding index.

**Next:** [Lesson 9: Durable execution](09-durable-execution.md)
