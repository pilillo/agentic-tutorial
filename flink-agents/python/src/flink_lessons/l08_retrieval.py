"""Lesson 8: retrieval. An embedding model, a vector store, and the built-in retrieval action.

Three resources: an embedding *connection* (Ollama), an embedding *setup* (which model), and a
*vector store* (Chroma) that uses the setup. An action sends a `ContextRetrievalRequestEvent`;
the built-in retrieval action embeds the query, searches the store, and answers with a
`ContextRetrievalResponseEvent` carrying the documents. The next action puts them in the prompt.

The store is filled before the job starts (`load_runbooks`), from this process: the job only
reads it. Chroma persists to a directory, because the job's Python runs inside the Flink JVM,
not in this process.

Run:  uv run python -m flink_lessons.l08_retrieval     (needs `ollama pull nomic-embed-text`)
"""

import shutil

import chromadb
from flink_agents.api.agents.agent import Agent
from flink_agents.api.chat_message import ChatMessage
from flink_agents.api.decorators import action, chat_model_setup, embedding_model_setup, vector_store
from flink_agents.api.events.chat_event import ChatRequestEvent, ChatResponseEvent
from flink_agents.api.events.context_retrieval_event import ContextRetrievalRequestEvent, ContextRetrievalResponseEvent
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.resource import ResourceDescriptor, ResourceName, ResourceType
from flink_agents.api.runner_context import RunnerContext
from flink_agents.integrations.embedding_models.local.ollama_embedding_model import OllamaEmbeddingModelConnection

from flink_lessons.common import PROJECT, chat_setup, model_name, records, run
from log_triage.config import setting

CHROMA_DIR = str(PROJECT / "out" / "l08_chroma")
EMBED_MODEL = "nomic-embed-text"
RUNBOOKS = {
    "rb-payments": "payments-api: card declines with psp gateway timeouts come from the provider sandbox under load; retries succeed. No action.",
    "rb-orders-oom": "orders: OutOfMemoryError in OrderExporter follows a batch-size change. Roll back the last deploy.",
    "rb-orders-db": "orders: connection refused to postgres-primary means the primary is down. Fail over to the replica.",
    "rb-auth": "auth: expired JWT warnings after mobile background refresh are expected. No action.",
    "rb-search": "search: slow queries during the nightly index rebuild need no action.",
}


def load_runbooks() -> None:
    shutil.rmtree(CHROMA_DIR, ignore_errors=True)
    embedder = OllamaEmbeddingModelConnection(base_url=setting("OLLAMA_BASE_URL"))
    collection = chromadb.PersistentClient(path=CHROMA_DIR).get_or_create_collection("runbooks")
    collection.upsert(
        ids=list(RUNBOOKS),
        documents=list(RUNBOOKS.values()),
        embeddings=[embedder.embed(text, model=EMBED_MODEL) for text in RUNBOOKS.values()],
    )


class RunbookAgent(Agent):
    @embedding_model_setup
    @staticmethod
    def embedder() -> ResourceDescriptor:
        return ResourceDescriptor(clazz=ResourceName.EmbeddingModel.OLLAMA_SETUP, connection="ollama_embeddings", model=EMBED_MODEL)

    @vector_store
    @staticmethod
    def runbooks() -> ResourceDescriptor:
        return ResourceDescriptor(
            clazz=ResourceName.VectorStore.CHROMA_VECTOR_STORE, embedding_model="embedder", collection="runbooks", persist_directory=CHROMA_DIR
        )

    @chat_model_setup
    @staticmethod
    def advisor() -> ResourceDescriptor:
        return chat_setup()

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

    @action(ChatResponseEvent.EVENT_TYPE)
    @staticmethod
    def answer(event: Event, ctx: RunnerContext) -> None:
        response = ChatResponseEvent.from_event(event)
        text = str(response.error) if response.is_failed else response.response.text.strip()
        record = ctx.sensory_memory.get("record")
        ctx.send_event(OutputEvent(output={"id": record["id"], "retrieved": ctx.sensory_memory.get("retrieved"), "advice": text}))


def add_embedding_connection(agents_env) -> None:
    agents_env.add_resource(
        "ollama_embeddings", ResourceType.EMBEDDING_MODEL_CONNECTION, ResourceDescriptor(clazz=ResourceName.EmbeddingModel.OLLAMA_CONNECTION, base_url=setting("OLLAMA_BASE_URL")),
    )


def main() -> None:
    print(f"model: {model_name()}, embeddings: {EMBED_MODEL}")
    load_runbooks()
    for output in sorted(run(RunbookAgent(), records(), setup=add_embedding_connection), key=lambda o: o["id"]):
        print(output)


if __name__ == "__main__":
    from flink_lessons.l08_retrieval import main

    main()
