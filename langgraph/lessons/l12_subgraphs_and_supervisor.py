"""Lesson 12: subgraphs and a supervisor (multi-agent).

A compiled graph is itself a node. Two ways to use one:
- add it directly: parent and subgraph share the state keys they have in common; keys only
  the subgraph knows stay private to it;
- call it from a node, mapping state in and out yourself (needed when schemas differ).

Multi-agent in LangGraph is the same idea: each specialist is a graph (here, a prebuilt
tool-calling agent with its own tools), and a supervisor node decides who works next,
until it decides it is done. The loop is explicit, so you can cap it.

Run:  uv run python -m lessons.l12_subgraphs_and_supervisor
"""

from typing import Literal, TypedDict

from langchain.agents import create_agent
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from pydantic import BaseModel

from lessons import ops
from lessons.common import get_model, model_name
from lessons.ops import Service

MAX_TURNS = 3


@tool
def db_status(service: Service) -> str:
    """Health of the databases a service uses."""
    return ops.db_status(service)


@tool
def recent_deploys(service: Service) -> str:
    """Deploys of a service in the last 7 days."""
    return ops.recent_deploys(service)


def specialist(name: str, tools: list, focus: str):
    """A specialist is a subgraph: a tool-calling agent that only knows its own tools."""
    agent = create_agent(get_model(), tools, system_prompt=f"You are the {focus} specialist. Use your tools, answer in two sentences.")

    def run(state: "State") -> Command[Literal["supervisor"]]:
        # called from a node: map the parent's state into the subgraph's, and the answer back
        incident = state["incident"]
        question = f"Service {incident.service} logged: {incident.message}\nCheck with your tool, then say what you found."
        answer = agent.invoke({"messages": [("user", question)]})
        calls = sum(len(getattr(m, "tool_calls", None) or []) for m in answer["messages"])
        finding = f"{name} ({calls} tool calls): {answer['messages'][-1].content.strip()}"
        return Command(goto="supervisor", update={"findings": state["findings"] + [finding]})

    run.__name__ = name
    return run


class Route(BaseModel):
    next: Literal["database_agent", "deploy_agent", "done"]
    reason: str


class State(TypedDict):
    incident: ops.Incident
    findings: list[str]
    turns: int


def supervisor(state: State) -> Command[Literal["database_agent", "deploy_agent", "__end__"]]:
    if state["turns"] >= MAX_TURNS:  # the cap is code, not a request to the model
        return Command(goto=END)
    consulted = {finding.split(" ")[0] for finding in state["findings"]}  # specialists already asked
    route = get_model().with_structured_output(Route).invoke(
        f"Incident on {state['incident'].service}: {state['incident'].message}\n"
        f"Findings so far: {state['findings'] or 'none'}\n"
        "Which specialist should look next: database_agent (databases), deploy_agent (recent deploys), "
        "or done if the findings explain it?"
    )
    print(f"   supervisor -> {route.next}: {route.reason[:110]}")
    if route.next == "done":
        return Command(goto=END)
    if route.next in consulted:  # also code: asking the same specialist twice adds nothing
        print(f"   supervisor: {route.next} already answered, stopping")
        return Command(goto=END)
    return Command(goto=route.next, update={"turns": state["turns"] + 1})


class PreCheckState(TypedDict):
    incident: ops.Incident  # shared with the parent
    findings: list[str]  # shared with the parent
    rate: str  # private: the parent never sees it


def measure(state: PreCheckState) -> dict:
    return {"rate": ops.error_rate(state["incident"].service)}


def summarise(state: PreCheckState) -> dict:
    return {"findings": state["findings"] + [f"pre_check (rules): {state['rate']}"]}


def pre_check_subgraph():
    builder = StateGraph(PreCheckState)
    builder.add_node(measure)
    builder.add_node(summarise)
    builder.add_edge(START, "measure")
    builder.add_edge("measure", "summarise")
    return builder.compile()


def build_graph():
    builder = StateGraph(State)
    builder.add_node("pre_check", pre_check_subgraph())  # a compiled graph added as a node
    builder.add_node(supervisor)
    builder.add_node(specialist("database_agent", [db_status], "database"))
    builder.add_node(specialist("deploy_agent", [recent_deploys], "deploys"))
    builder.add_edge(START, "pre_check")
    builder.add_edge("pre_check", "supervisor")
    return builder.compile()


def main() -> None:
    print(f"model: {model_name()}")
    graph = build_graph()
    for incident in load_incidents_to_show():
        print(f"\n{incident.incident_id} {incident.service}: {incident.message[:70]}")
        result = graph.invoke({"incident": incident, "findings": [], "turns": 0})
        for finding in result["findings"]:
            print(f"   {finding}")


def load_incidents_to_show() -> list[ops.Incident]:
    return ops.load_incidents()[:2]  # the two orders incidents


if __name__ == "__main__":
    main()
