"""Lesson 7b: long-term memory. Mem0 writing facts to a vector store, outside Flink state.

`ctx.long_term_memory` exists when three options name resources of the agent:
`long-term-memory.mem0.chat-model-setup`, `...embedding-model-setup` and `...vector-store`.
Flink Agents then builds a Mem0 `Memory` on those resources. Every call is scoped by
Mem0's `user_id` = the job identifier, `agent_id` = the record's key, and `run_id` = the
memory set's name: memory is per job, key and set, not shared across keys.

`MemorySet.add(text)` is not a plain insert: Mem0 asks the chat model to extract facts from
the text and to decide, against similar facts already stored, whether to add, update or skip
each one. Then it embeds the facts and writes them to the vector store.

The lesson runs four short jobs on one Chroma directory and prints what each operation
returned, then what the vector store holds:

1. add a fact under `orders`; search for it from `orders` and from `payments-api`; add the
   same fact again (what a replayed record does); list the set;
2. a new job without `job-identifier`: list `orders`' set;
3. and 4. two jobs with `job-identifier` set: add, then list from the second job.

Run:  uv run python -m flink_lessons.l07b_long_term_memory   (needs `ollama pull nomic-embed-text`)
"""

import shutil
import time

import chromadb
from flink_agents.api.agents.agent import Agent
from flink_agents.api.core_options import AgentConfigOptions
from flink_agents.api.decorators import action, chat_model_setup, embedding_model_setup, vector_store
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.memory.long_term_memory import LongTermMemoryOptions
from flink_agents.api.resource import ResourceDescriptor, ResourceName
from flink_agents.api.runner_context import RunnerContext

from flink_lessons.common import PROJECT, chat_setup, model_name, run
from flink_lessons.l08_retrieval import EMBED_MODEL, add_embedding_connection

CHROMA_DIR = str(PROJECT / "out" / "l07b_chroma")
COLLECTION = "long_term_memory"
FACT = "The orders service stores its data in postgres-primary; when it is down, fail over to postgres-replica."
QUESTION = "Which database does the orders service use?"


class LongTermMemoryAgent(Agent):
    @chat_model_setup
    @staticmethod
    def memory_model() -> ResourceDescriptor:  # the model Mem0 uses to extract and merge facts
        return chat_setup()

    @embedding_model_setup
    @staticmethod
    def embedder() -> ResourceDescriptor:
        return ResourceDescriptor(clazz=ResourceName.EmbeddingModel.OLLAMA_SETUP, connection="ollama_embeddings", model=EMBED_MODEL)

    @vector_store
    @staticmethod
    def memory_store() -> ResourceDescriptor:
        return ResourceDescriptor(
            clazz=ResourceName.VectorStore.CHROMA_VECTOR_STORE, embedding_model="embedder", collection=COLLECTION, persist_directory=CHROMA_DIR
        )

    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def remember(event: Event, ctx: RunnerContext) -> None:
        step = InputEvent.from_event(event).input
        started = time.time()
        try:
            facts = ctx.long_term_memory.get_memory_set("facts")  # per job, key and set name
            if step["op"] == "add":
                # A demo: in production, run memory writes through ctx.durable_execute_async (see lesson 9).
                ids = facts.add(step["text"])
                found = [item.value for item in facts.get(ids=ids)] if ids else []
            elif step["op"] == "search":
                found = [item.value for item in facts.search(step["text"], limit=3)]
            else:
                found = [item.value for item in facts.get(limit=20)]
            result = {"found": found}
        except Exception as error:  # noqa: BLE001  (shown in the output, not hidden)
            result = {"error": f"{type(error).__name__}: {error}"[:300]}
        ctx.send_event(
            OutputEvent(
                output={
                    "id": step["id"],
                    "key": step["key"],
                    "op": step["op"],
                    "job": getattr(ctx.long_term_memory, "job_id", None),
                    "seconds": round(time.time() - started, 1),
                    **result,
                }
            )
        )


def configure(job_identifier: str | None = None):
    def setup(agents_env) -> None:
        add_embedding_connection(agents_env)
        config = agents_env.get_config()
        config.set(LongTermMemoryOptions.Mem0.CHAT_MODEL_SETUP, "memory_model")
        config.set(LongTermMemoryOptions.Mem0.EMBEDDING_MODEL_SETUP, "embedder")
        config.set(LongTermMemoryOptions.Mem0.VECTOR_STORE, "memory_store")
        if job_identifier:
            config.set(AgentConfigOptions.JOB_IDENTIFIER, job_identifier)

    return setup


def step(step_id: str, key: str, op: str, text: str = "") -> dict:
    return {"id": step_id, "key": key, "op": op, "text": text}


JOBS = [
    ("1: one job, two keys", None, [
        step("a1", "orders", "add", FACT),
        step("a2", "orders", "search", QUESTION),
        step("a3", "payments-api", "search", QUESTION),
        step("a4", "orders", "add", FACT),  # the same text again, as a replayed record would send it
        step("a5", "orders", "list"),
    ]),
    ("2: a new job, no job-identifier", None, [step("b1", "orders", "list")]),
    ("3: job-identifier=l07b", "l07b", [step("c1", "orders", "add", FACT)]),
    ("4: another job, job-identifier=l07b", "l07b", [step("d1", "orders", "list")]),
]


def show_store() -> None:
    collection = chromadb.PersistentClient(path=CHROMA_DIR).get_collection(COLLECTION)
    stored = collection.get(include=["documents", "metadatas"])
    print(f"--- the vector store: {len(stored['ids'])} entries in Chroma collection {COLLECTION!r}")
    for document, metadata in zip(stored["documents"], stored["metadatas"]):
        scope = {k: metadata.get(k) for k in ("user_id", "agent_id", "run_id")}
        print(f"{scope}  {document or metadata.get('data')!r}")


def main() -> None:
    print(f"model: {model_name()}, embeddings: {EMBED_MODEL}")
    shutil.rmtree(CHROMA_DIR, ignore_errors=True)
    for title, job_identifier, steps in JOBS:
        print(f"=== job {title}")
        for output in run(LongTermMemoryAgent(), steps, key="key", setup=configure(job_identifier)):
            print(output)
    show_store()


if __name__ == "__main__":
    from flink_lessons.l07b_long_term_memory import main

    main()
