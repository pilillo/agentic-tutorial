---
title: "Lesson 4: Tools"
description: "The tool-calling loop built by hand with ToolNode, then the prebuilt create_agent."
order: 4
---

# Lesson 4: Tools

**Goal:** let the model call functions, and see the loop that makes an "agent".
**File:** [`lessons/l04_tools.py`](../lessons/l04_tools.py)

## The idea

A tool-calling ("ReAct") agent is a cycle of two nodes: the model either asks for tool calls
or answers. In LangGraph you build that cycle yourself, or take it prebuilt:

- `model.bind_tools(tools)` tells the model which tools exist;
- `ToolNode(tools)` runs every tool call in the last AI message and appends the results;
- `tools_condition` routes to `"tools"` when there are tool calls, else to `END`.

`langchain.agents.create_agent(model, tools)` builds the same graph. It replaced
`langgraph.prebuilt.create_react_agent`, deprecated in LangGraph 1.x, and adds middleware
hooks for retries, summaries, approvals and more.

## The code

<!-- excerpt: ../lessons/l04_tools.py#recent_deploys,build_by_hand,build_prebuilt -->
```python
@tool
def recent_deploys(service: Service) -> str:
    """Deploys of a service in the last 7 days."""
    return ops.recent_deploys(service)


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
```

<!-- excerpt: ../lessons/ops.py#Service -->
```python
Service = Literal["orders", "payments-api", "auth", "search"]  # an enum in the tool schemas
```

## Run it

```text
by hand: nodes ['__start__', 'agent', 'tools', '__end__']
   call   recent_deploys({'service': 'orders'})
   call   runbook({'service': 'orders'})
   result v4.2.0 deployed 2026-12-08T08:52Z: new OrderExporter batch size (1k -> 50k)
   result OutOfMemoryError in OrderExporter: usually a batch-size change; roll back the la
   answer Yes, a recent deploy was done, and the runbook suggests rolling back the deploy. The error is typically due to a batch-size change, so you should roll back the last deploy. Check the primary PostgreSQL server for connection issues and fail over if necessary.

create_agent: nodes ['__start__', 'model', 'tools', '__end__']
   (the same calls and answer)
```

Same graph shape, same calls. The prebuilt one names its model node `model`.

## What can go wrong

The first version typed the argument as `service: str`. The model passed the class name from
the log line instead of the service:

```text
   call   recent_deploys({'service': 'OrderExporter'})
   call   runbook({'service': 'OrderExporter'})
   result unknown service 'OrderExporter'
   result no runbook for 'OrderExporter': escalate
   answer There was no recent deploy for the service 'OrderExporter', and no runbook is available for it. Escalate this issue to the appropriate team for further investigation.
```

The tool said "unknown service", and the model reported it as "**there was no recent
deploy**", which is false and confidently put. Typing the argument as a `Literal` makes it an
enum in the tool's JSON schema; with that change, both agents called the tools with `orders`.
Constrain arguments in the signature, not in the prompt.

Even then, the final answer adds a postgres check that the question didn't ask about: the
runbook mentioned it.

## In the other frameworks

- **PydanticAI** ([lesson 3](../../pydantic-ai/docs/03-tools.md)): `@agent.tool_plain`;
  the loop is built in and not a graph you can edit. Arguments are validated by Pydantic,
  and a validation error goes back to the model as a retry.
- **Flink Agents** ([lesson 4](../../flink-agents/docs/04-tools.md) and the prebuilt
  [ReAct agent, lesson 5](../../flink-agents/docs/05-react-agent.md)): `@tool` resources, run
  by a built-in action when the chat response asks for them.

**Next:** [Lesson 5: Routing](05-routing.md)
