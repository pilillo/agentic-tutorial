---
title: "Lesson 12: Subgraphs and a supervisor"
description: "A compiled graph is a node. Multi-agent is a supervisor routing between specialist graphs, with the loop capped in code."
order: 12
---

# Lesson 12: Subgraphs and a supervisor

**Goal:** compose graphs, and see what multi-agent means in LangGraph, and how it fails
on a small model.
**File:** [`lessons/l12_subgraphs_and_supervisor.py`](../lessons/l12_subgraphs_and_supervisor.py)

## The idea

A compiled graph can be a node of another graph, in two ways:

- **added directly** (`add_node("pre_check", subgraph)`): parent and subgraph share the state
  keys they have in common. Keys only the subgraph declares stay private to it.
- **called from a node**: you map the state in and out yourself. That's needed when the
  schemas differ, as with a prebuilt agent whose state is a message list.

**Multi-agent** is the same idea. Each specialist is a graph (here, a `create_agent`
with its own tools), and a **supervisor** node decides who works next until it says
"done". The loop is a plain edge in your graph, so you can cap it.

## The code

<!-- excerpt: ../lessons/l12_subgraphs_and_supervisor.py#PreCheckState,specialist,supervisor,build_graph -->
```python
class PreCheckState(TypedDict):
    incident: ops.Incident  # shared with the parent
    findings: list[str]  # shared with the parent
    rate: str  # private: the parent never sees it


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


def build_graph():
    builder = StateGraph(State)
    builder.add_node("pre_check", pre_check_subgraph())  # a compiled graph added as a node
    builder.add_node(supervisor)
    builder.add_node(specialist("database_agent", [db_status], "database"))
    builder.add_node(specialist("deploy_agent", [recent_deploys], "deploys"))
    builder.add_edge(START, "pre_check")
    builder.add_edge("pre_check", "supervisor")
    return builder.compile()
```

## Run it

```text
INC-67985d22 orders: ERROR java.lang.OutOfMemoryError: Java heap space in OrderExporter
   supervisor -> database_agent: The error `java.lang.OutOfMemoryError: Java heap space` is likely related to memory usage during the export pr
   supervisor -> database_agent: The error is related to memory usage in the OrderExporter, which is a service related to the database. The dat
   supervisor: database_agent already answered, stopping
   pre_check (rules): 31% of requests failing
   database_agent (1 tool calls): The service "orders" is down, indicating a potential issue with the database infrastructure. The error message "java.lang.OutOfMemoryError: Java heap space" suggests that there might be a memory-related problem in the OrderExporter component.

INC-5bac1d21 orders: ERROR connection refused to postgres-primary:5432, 3 retries failed
   supervisor -> database_agent: The error message indicates a connection issue to the PostgreSQL database (postgres-primary:5432). This is a *
   supervisor -> database_agent: The findings explicitly state that the PostgreSQL primary instance is unreachable, and the issue is related to
   supervisor: database_agent already answered, stopping
   pre_check (rules): 31% of requests failing
   database_agent (1 tool calls): The service "orders" is currently down, as the PostgreSQL primary instance is unreachable. The replica is healthy with a low lag.
```

The postgres outage is right: one specialist, one tool call, the correct finding. The OOM
isn't: the supervisor sent it to the database specialist (twice), never to the deploy
specialist that would have found the batch-size change, and the database specialist
concluded "orders is down".

## What can go wrong

The first version showed worse, and it's worth knowing what each fix was:

- **Specialists answered without calling their tools** (`0 tool calls`, "I will check the
  database status…"). The user message only contained the log line. Adding "Check with
  your tool, then say what you found" fixed it. In [lesson 4](04-tools.md), a real question
  was enough.
- **The supervisor looped on one specialist** until `MAX_TURNS`. The "already answered"
  check, in code, now ends that after one repeat. Never leave termination to the model.
- **Routing the OOM to the database specialist** isn't fixed. A 1.7B model doesn't reliably
  connect a heap error to a deploy. When the routes are this few and this predictable,
  [lesson 5](05-routing.md)'s approach (rules, then one classification) beats a supervisor.

Multi-agent costs more model calls (here 3–4 per incident instead of 1), and each call is
a chance to go wrong. Use it when specialists really need different tools, prompts or
models, not to look sophisticated.

## In the other frameworks

- **PydanticAI** ([lesson 7](../../pydantic-ai/docs/07-multi-agent.md)): an agent called from
  another agent's tool, sharing usage limits. Simpler, but the delegation is a tool call, not
  a graph edge you can cap and inspect.
- **Flink Agents**: one agent per job graph. "Multi-agent" means several actions in the same
  agent, or several agents connected by topics.

**Next:** [Lesson 13: Streaming](13-streaming.md)
