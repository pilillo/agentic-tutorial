"""Lesson 10: long-term memory with the Store, and per-run context.

A checkpointer is memory *within* a thread (one incident). The Store is memory *across*
threads: here, past resolutions per service, which any later incident can read. Items live
under a namespace tuple, ("resolutions", "orders"), with a key and a JSON value.

Nodes reach the store, and per-run read-only context (like PydanticAI's deps), through
`runtime: Runtime[Context]`.

The lesson diagnoses the postgres outage twice: with an empty store, then with one past
resolution remembered for "orders". Then it stores the new resolution, in SQLite, so the
next process sees it too.

Run:  uv run python -m lessons.l10_long_term_memory
"""

from dataclasses import dataclass
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.store.sqlite import SqliteStore

from lessons.common import get_model, model_name
from lessons.ops import OUT, Diagnosis, Incident, load_incidents

STORE_DB = OUT / "l10_store.db"
PAST = {
    "incident_id": "INC-0f3e2a11",
    "date": "2026-11-02",
    "symptom": "connection refused to postgres-primary:5432",
    "cause": "dependency_down: primary's disk full",
    "fix": "failed over to the replica, then grew the disk",
}


@dataclass
class Context:
    oncall: str  # who is running this; read-only for the whole run


class State(TypedDict, total=False):
    incident: Incident
    memories: list[dict]
    diagnosis: Diagnosis


def recall(state: State, runtime: Runtime[Context]) -> dict:
    items = runtime.store.search(("resolutions", state["incident"].service), limit=3)
    return {"memories": [item.value for item in items]}


def diagnose(state: State, runtime: Runtime[Context]) -> dict:
    incident = state["incident"]
    past = "\n".join(f"- {m['date']}: {m['symptom']} -> {m['cause']}; fix: {m['fix']}" for m in state["memories"])
    prompt = (
        f"On-call: {runtime.context.oncall}. Service {incident.service}.\n<log>{incident.message}</log>\n"
        f"Past resolutions for this service:\n{past or '- none'}\nWhat is the most likely cause?"
    )
    return {"diagnosis": get_model().with_structured_output(Diagnosis).invoke(prompt)}


def remember(state: State, runtime: Runtime[Context]) -> dict:
    incident, diagnosis = state["incident"], state["diagnosis"]
    runtime.store.put(
        ("resolutions", incident.service),
        incident.incident_id,  # key: storing the same incident again overwrites, never duplicates
        {"incident_id": incident.incident_id, "date": incident.event_time[:10], "symptom": incident.message[:80],
         "cause": f"{diagnosis.cause}: {diagnosis.summary[:80]}", "fix": "pending"},
    )
    return {}


def build_graph(store):
    builder = StateGraph(State, context_schema=Context)
    for node in (recall, diagnose, remember):
        builder.add_node(node)
    builder.add_edge(START, "recall")
    builder.add_edge("recall", "diagnose")
    builder.add_edge("diagnose", "remember")
    builder.add_edge("remember", END)
    return builder.compile(store=store)


def main() -> None:
    print(f"model: {model_name()}")
    OUT.mkdir(exist_ok=True)
    STORE_DB.unlink(missing_ok=True)
    incident = load_incidents()[1]  # orders: connection refused to postgres-primary
    with SqliteStore.from_conn_string(str(STORE_DB)) as store:
        store.setup()  # creates the tables
        graph = build_graph(store)
        context = Context(oncall="dana")
        for label in ("empty store", "one past resolution"):
            if label == "one past resolution":
                store.put(("resolutions", "orders"), PAST["incident_id"], PAST)
            store.delete(("resolutions", "orders"), incident.incident_id)  # forget this run's own entry
            result = graph.invoke({"incident": incident}, context=context)
            d = result["diagnosis"]
            print(f"\n{label}: recalled {len(result['memories'])} -> {d.cause}: {d.summary}")
        print("\nstored for 'orders' now:")
        for item in store.search(("resolutions", "orders")):
            print(f"   {item.key}: {item.value['cause'][:70]}")


if __name__ == "__main__":
    main()
