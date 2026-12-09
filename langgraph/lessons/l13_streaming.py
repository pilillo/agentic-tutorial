"""Lesson 13: streaming. See a run while it happens, not only its result.

`graph.stream(input, stream_mode=...)` yields as the run goes. The modes, which you can
combine by passing a list:
- "values":   the whole state after each step;
- "updates":  what each node returned, as it finishes;
- "messages": LLM tokens as they are generated, from any model call inside any node;
- "custom":   whatever a node sends with `get_stream_writer()` (progress, partial results).

With a list of modes, each item is a (mode, data) pair.

Run:  uv run python -m lessons.l13_streaming
"""

import time
from typing import TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from lessons import ops
from lessons.common import get_model, model_name


class State(TypedDict, total=False):
    incident: ops.Incident
    context: str
    explanation: str


def gather_context(state: State) -> dict:
    write = get_stream_writer()
    service = state["incident"].service
    parts = []
    for name, lookup in (("deploys", ops.recent_deploys), ("errors", ops.error_rate), ("database", ops.db_status)):
        write({"progress": f"checking {name}"})
        parts.append(f"{name}: {lookup(service)}")
    return {"context": "\n".join(parts)}


def explain(state: State) -> dict:
    incident = state["incident"]
    reply = get_model().invoke(
        f"Explain this incident to the on-call engineer in three short sentences.\n"
        f"Service {incident.service}: {incident.message}\n{state['context']}"
    )
    return {"explanation": reply.content}


def build_graph():
    builder = StateGraph(State)
    builder.add_node(gather_context)
    builder.add_node(explain)
    builder.add_edge(START, "gather_context")
    builder.add_edge("gather_context", "explain")
    builder.add_edge("explain", END)
    return builder.compile()


def main() -> None:
    print(f"model: {model_name()}")
    graph = build_graph()
    incident = ops.load_incidents()[1]
    started, first_token, tokens = time.time(), None, 0
    for mode, data in graph.stream({"incident": incident}, stream_mode=["updates", "custom", "messages"]):
        if mode == "custom":
            print(f"[custom]   {data['progress']}")
        elif mode == "updates":
            for node, update in data.items():
                print(f"\n[updates]  {node} finished, wrote {sorted(update)}")
        elif mode == "messages":
            chunk, metadata = data  # a token chunk, and which node it came from
            if first_token is None:
                first_token = time.time() - started
                print(f"[messages] from node {metadata['langgraph_node']!r}: ", end="")
            tokens += 1
            print(chunk.content, end="", flush=True)
    print(f"\n\nfirst token after {first_token:.1f}s, {tokens} chunks, done after {time.time() - started:.1f}s")


if __name__ == "__main__":
    main()
