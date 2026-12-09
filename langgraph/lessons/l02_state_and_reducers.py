"""Lesson 2: state keys, reducers, and what happens when two nodes write the same key.

By default a node's update *replaces* a key. When two nodes run in the same step (parallel
branches) and both write one key, LangGraph can't choose and fails. A *reducer* says how to
combine updates: append, add, merge by message id...

Run:  uv run python -m lessons.l02_state_and_reducers
"""

import operator
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langgraph.errors import InvalidUpdateError
from langgraph.graph import END, START, StateGraph, add_messages

from lessons.ops import error_rate, recent_deploys, runbook


class NoReducer(TypedDict):
    service: str
    evidence: list[str]  # plain key: last write wins, and two writes in one step fail


class WithReducer(TypedDict):
    service: str
    evidence: Annotated[list[str], operator.add]  # reducer: lists from each node are concatenated


def check_deploys(state) -> dict:
    return {"evidence": [f"deploys: {recent_deploys(state['service'])}"]}


def check_errors(state) -> dict:
    return {"evidence": [f"errors: {error_rate(state['service'])}"]}


def check_runbook(state) -> dict:
    return {"evidence": [f"runbook: {runbook(state['service'])[:60]}..."]}


def fan_out(state_schema):
    """START -> three checks in parallel -> END. They run in one step ("superstep")."""
    builder = StateGraph(state_schema)
    for node in (check_deploys, check_errors, check_runbook):
        builder.add_node(node)
        builder.add_edge(START, node.__name__)
        builder.add_edge(node.__name__, END)
    return builder.compile()


class Chat(TypedDict):
    # add_messages appends new messages but *replaces* one whose id already exists: how a
    # graph edits a message (e.g. a corrected tool call) instead of duplicating it.
    messages: Annotated[list[AnyMessage], add_messages]


def main() -> None:
    try:
        fan_out(NoReducer).invoke({"service": "orders", "evidence": []})
    except InvalidUpdateError as error:
        print(f"without a reducer: {type(error).__name__}: {str(error).splitlines()[0]}")

    result = fan_out(WithReducer).invoke({"service": "orders", "evidence": []})
    print("with operator.add:")
    for line in result["evidence"]:
        print("  ", line)

    merged = add_messages(
        [HumanMessage("diagnose orders", id="1"), AIMessage("cause: unknown", id="2")],
        [AIMessage("cause: bad deploy (v4.2.0)", id="2"), HumanMessage("thanks", id="3")],
    )
    print("add_messages:", [f"{m.id}:{m.content}" for m in merged])


if __name__ == "__main__":
    main()
