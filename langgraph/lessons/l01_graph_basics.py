"""Lesson 1: a graph is state + nodes + edges. No model yet.

LangGraph's core is not about LLMs: it runs functions ("nodes") over a shared state, in the
order the edges say. A node gets the current state and returns a *partial update*.

Run:  uv run python -m lessons.l01_graph_basics
"""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from lessons.ops import load_incidents, recent_deploys, runbook


class IncidentState(TypedDict, total=False):
    service: str
    message: str
    deploys: str
    runbook: str
    severity: str


def gather_context(state: IncidentState) -> dict:
    # Return only the keys you change: LangGraph merges them into the state.
    return {"deploys": recent_deploys(state["service"]), "runbook": runbook(state["service"])}


def assess(state: IncidentState) -> dict:
    recent = "deployed 2026-12-08" in state["deploys"]
    return {"severity": "high" if recent or "refused" in state["message"] else "medium"}


def build_graph():
    builder = StateGraph(IncidentState)
    builder.add_node(gather_context)  # the node's name is the function's name
    builder.add_node(assess)
    builder.add_edge(START, "gather_context")
    builder.add_edge("gather_context", "assess")
    builder.add_edge("assess", END)
    return builder.compile()  # checks the wiring: unknown nodes, unreachable nodes...


def main() -> None:
    graph = build_graph()
    print(graph.get_graph().draw_mermaid())
    for incident in load_incidents():
        result = graph.invoke({"service": incident.service, "message": incident.message})
        print(f"{incident.incident_id} {incident.service:<13} severity={result['severity']}")
        print(f"   deploys: {result['deploys']}")


if __name__ == "__main__":
    main()
