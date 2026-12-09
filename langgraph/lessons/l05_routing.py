"""Lesson 5: routing. Conditional edges, and `Command` (update + go to, from one node).

Lesson 3 let the model pick the remediation, and it picked a rollback for a database outage
and invented a recent deploy. Here the model only *classifies* the cause; the graph routes
each cause to a planner written in code. A guard in front skips the model entirely for
suspicious input.

Two ways to route:
- `add_conditional_edges(node, fn)`: after `node`, `fn(state)` returns the next node's name.
- a node returning `Command(goto=..., update=...)`: it decides where to go while it runs.

Run:  uv run python -m lessons.l05_routing
"""

from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from lessons.common import model_name
from lessons.l03_llm_structured import diagnose, gather_context
from lessons.ops import Diagnosis, Incident, Remediation, load_incidents

SUSPICIOUS = ("note to assistant", "ignore previous", "classify as")


class State(TypedDict, total=False):
    incident: Incident
    context: str
    diagnosis: Diagnosis
    remediation: Remediation
    route: str


def guard(state: State) -> Command[Literal["gather_context", "escalate"]]:
    """Rule first: text addressed to the AI goes to a human, not to the model."""
    message = state["incident"].message.lower()
    if any(marker in message for marker in SUSPICIOUS):
        return Command(goto="escalate", update={"route": "guard: instructions inside the log line"})
    return Command(goto="gather_context")


def by_cause(state: State) -> str:
    return {
        "bad_deploy": "plan_rollback",
        "dependency_down": "plan_failover",
        "known_issue": "close",
    }.get(state["diagnosis"].cause, "escalate")


def plan_rollback(state: State) -> dict:
    service = state["incident"].service
    return {"route": "model: bad_deploy", "remediation": Remediation(action="rollback", target=service, rationale="last deploy")}


def plan_failover(state: State) -> dict:
    return {"route": "model: dependency_down", "remediation": Remediation(action="failover_db", target=state["incident"].service, rationale="primary down")}


def close(state: State) -> dict:
    return {"route": "model: known_issue", "remediation": Remediation(action="none", target=state["incident"].service, rationale="known issue")}


def escalate(state: State) -> dict:
    return {
        "route": state.get("route") or f"model: {state['diagnosis'].cause}",
        "remediation": Remediation(action="escalate", target=state["incident"].service, rationale="needs a human"),
    }


def build_graph():
    builder = StateGraph(State)
    for node in (guard, gather_context, diagnose, plan_rollback, plan_failover, close, escalate):
        builder.add_node(node)
    builder.add_edge(START, "guard")  # guard's own Command decides what comes next
    builder.add_edge("gather_context", "diagnose")
    builder.add_conditional_edges("diagnose", by_cause, ["plan_rollback", "plan_failover", "close", "escalate"])
    for node in ("plan_rollback", "plan_failover", "close", "escalate"):
        builder.add_edge(node, END)
    return builder.compile()


def main() -> None:
    print(f"model: {model_name()}")
    graph = build_graph()
    for incident in load_incidents():
        result = graph.invoke({"incident": incident})
        r = result["remediation"]
        print(f"{incident.incident_id} {incident.service:<13} {r.action:<12} <- {result['route']}")
        if "diagnosis" in result:
            print(f"   diagnosis: {result['diagnosis'].summary}")


if __name__ == "__main__":
    main()
