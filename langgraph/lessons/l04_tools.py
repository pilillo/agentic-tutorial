"""Lesson 4: tools. The agent loop built by hand, then the prebuilt one.

A "ReAct" agent is a two-node cycle: the model either calls tools or answers. In LangGraph
you can see (and change) that loop: `ToolNode` runs the tool calls, `tools_condition`
routes back to the model or ends. `langchain.agents.create_agent` builds the same graph
for you (it replaced the deprecated `langgraph.prebuilt.create_react_agent`).

Run:  uv run python -m lessons.l04_tools
"""

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from lessons import ops
from lessons.common import get_model, model_name
from lessons.ops import Service


@tool
def recent_deploys(service: Service) -> str:
    """Deploys of a service in the last 7 days."""
    return ops.recent_deploys(service)


@tool
def error_rate(service: Service) -> str:
    """Current share of failing requests for a service."""
    return ops.error_rate(service)


@tool
def runbook(service: Service) -> str:
    """The on-call runbook for a service."""
    return ops.runbook(service)


TOOLS = [recent_deploys, error_rate, runbook]
SYSTEM = "You are an SRE assistant. Use the tools to check facts before answering. Be brief."


def build_by_hand():
    model = get_model().bind_tools(TOOLS)

    def agent(state: MessagesState) -> dict:
        return {"messages": [model.invoke([("system", SYSTEM), *state["messages"]])]}

    builder = StateGraph(MessagesState)
    builder.add_node(agent)
    builder.add_node("tools", ToolNode(TOOLS))  # runs every tool call of the last AI message
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)  # -> "tools" if tool calls, else END
    builder.add_edge("tools", "agent")
    return builder.compile()


def build_prebuilt():
    return create_agent(get_model(), TOOLS, system_prompt=SYSTEM)


def show(messages) -> None:
    for message in messages:
        if isinstance(message, AIMessage) and message.tool_calls:
            for call in message.tool_calls:
                print(f"   call   {call['name']}({call['args']})")
        elif isinstance(message, ToolMessage):
            print(f"   result {message.content[:80]}")
        elif isinstance(message, AIMessage):
            print(f"   answer {message.content.strip()}")


def main() -> None:
    print(f"model: {model_name()}")
    question = "orders is throwing OutOfMemoryError in OrderExporter. Was there a recent deploy, and what does the runbook say?"
    for name, graph in (("by hand", build_by_hand()), ("create_agent", build_prebuilt())):
        print(f"\n{name}: nodes {list(graph.get_graph().nodes)}")
        result = graph.invoke({"messages": [("user", question)]})
        show(result["messages"][1:])


if __name__ == "__main__":
    main()
