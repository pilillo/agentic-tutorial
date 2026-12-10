---
title: "Lesson 10: Long-term memory"
description: "The Store: memory shared across threads. It helped the diagnosis, and taught the model a false fact."
order: 10
---

# Lesson 10: Long-term memory

**Goal:** let one incident learn from past ones, and see the risk that comes with it.
**File:** [`lessons/l10_long_term_memory.py`](../lessons/l10_long_term_memory.py)

## The idea

A checkpointer is memory **within** a thread. The **Store** is memory **across** threads:
JSON documents under a namespace tuple, `("resolutions", "orders")`, with a key. Stores:
`InMemoryStore`, `SqliteStore`, `PostgresStore`; with an embedding index configured,
`search(namespace, query=...)` is semantic.

Nodes get the store, and read-only per-run **context** (who's on call; like PydanticAI's
`deps`), through a `runtime: Runtime[Context]` parameter.

## The code

<!-- excerpt: ../lessons/l10_long_term_memory.py#recall,remember,build_graph -->
```python
def recall(state: State, runtime: Runtime[Context]) -> dict:
    items = runtime.store.search(("resolutions", state["incident"].service), limit=3)
    return {"memories": [item.value for item in items]}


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
```

The lesson diagnoses the postgres outage twice: with an empty store, and with one past
resolution for `orders` (a November outage: "primary's disk full; failed over to the
replica").

## Run it

Two runs on `qwen3:1.7b`:

```text
empty store: recalled 0 -> unknown: The error message indicates a connection refused to the PostgreSQL container `postgres-primary` on port 5432. Since no past resolutions are listed, the most likely cause is that the PostgreSQL container is not running, the network is not configured correctly, or the container is not accessible from the current service instance.

one past resolution: recalled 1 -> dependency_down: Primary's disk is full, leading to connection refusal to the PostgreSQL primary instance.

stored for 'orders' now:
   INC-5bac1d21: dependency_down: Primary's disk is full, leading to connection refusal
   INC-0f3e2a11: dependency_down: primary's disk full
```

```text
one past resolution: recalled 1 -> dependency_down: The error indicates a dependency issue with the primary PostgreSQL database. The most likely cause is that the primary database is unreachable due to a dependency problem, such as a disk full error, which was resolved by failing over to the replica and growing the disk.
```

## What can go wrong

The memory helped: `unknown` became `dependency_down`, which is the right category. But in both
runs the model **took the old cause as today's fact**: "Primary's disk is full". Nothing
today says so. In this tutorial's ops world the primary is *unreachable*
(`db_status` in [ops.py](../lessons/ops.py)), not full. Then `remember` stored that claim as
this incident's cause. The next incident will recall *two* "disk full" outages, and believe
it more.

That's how memory poisons itself, with no attacker involved. Guards that help:

- **Label memories as hints, not evidence**, in the prompt. The
  [capstone](15-incident-response.md) says "Past incidents on this service (may be unrelated,
  not evidence)".
- **Store what was confirmed, not what was guessed.** Write the resolution after a human
  approved it, with its outcome, as the capstone does. Don't write the model's first guess.
- **Keep provenance** (incident id, date, who confirmed it) so a bad memory can be found and
  deleted.

PydanticAI [lesson 14](../../pydantic-ai/docs/14-long-term-memory.md) covers deliberate
poisoning: users planting "facts".

## In the other frameworks

- **PydanticAI** ([lesson 14](../../pydantic-ai/docs/14-long-term-memory.md)): no store;
  you bring a database and inject memories through dynamic instructions.
- **Flink Agents** ([lesson 7](../../flink-agents/docs/07-memory.md)): `short_term_memory`
  is per key (here: per service) and checkpointed with the job. Its long-term memory (Mem0) is
  per job and key too, so it is no Store: knowledge shared across keys goes through a vector
  store read by retrieval ([lesson 8](../../flink-agents/docs/08-retrieval.md)).

**Next:** [Lesson 11: Fan-out](11-fan-out.md)
