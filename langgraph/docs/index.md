---
title: "Building workflows with LangGraph: a hands-on series"
description: "From a first graph to checkpoints, human approval, durable side effects and multi-agent, around one incident-response workflow."
order: 0
---

# Building workflows with LangGraph

This series builds one workflow, **incident response**, and adds one LangGraph component per
lesson. Every lesson is a runnable module in [`lessons/`](../lessons/), and every page explains
it with the concept, the code (copied from the lesson by a script, so it's always current),
real output on `qwen3:1.7b`, what goes wrong, and **how PydanticAI and Flink Agents do the same
thing**.

The incidents are real output of the [Flink Agents](../../flink-agents/README.md) log-triage
job, and the resolutions this workflow writes are read by the
[PydanticAI](../../pydantic-ai/README.md) on-call assistant: see [the pipeline](../../docs/pipeline.md).

## Reading paths

| You want to… | Read |
|---|---|
| See what LangGraph is, without models | Lessons 1, 2, 5 |
| Understand what LangGraph adds over an agent library | Lessons 6, 7, 8, 9 |
| Build agents inside a graph | Lessons 3, 4, 12 |
| Compare with PydanticAI and Flink Agents | the "In the other frameworks" section of each page, then [What each framework provides](../../docs/frameworks.md) |

## The lessons

**Graphs**

1. [Graph basics](01-graph-basics.md): state, nodes, edges
2. [State and reducers](02-state-and-reducers.md): merging updates from parallel nodes
3. [A model node and structured output](03-llm-structured.md)
4. [Tools](04-tools.md): the agent loop by hand, then prebuilt
5. [Routing](05-routing.md): the model classifies, code decides

**Persistence: what LangGraph is for**

6. [Checkpointers and threads](06-checkpointers.md): crash, resume, durability modes
7. [Human in the loop](07-human-in-the-loop.md): pause for days, resume elsewhere
8. [Time travel](08-time-travel.md): inspect and fork past steps
9. [Durable side effects](09-durable-side-effects.md): tasks, and why actions need a key
10. [Long-term memory](10-long-term-memory.md): the Store, and memory that poisons itself

**Scale and composition**

11. [Fan-out](11-fan-out.md): `Send`, map-reduce
12. [Subgraphs and a supervisor](12-subgraphs-and-supervisor.md): multi-agent
13. [Streaming](13-streaming.md): updates, progress, tokens
14. [Testing](14-testing.md): no model, under a second

**Putting it together**

15. [The incident-response workflow](15-incident-response.md): the pipeline's second stage

## About the output shown

Every output on these pages comes from a real run of the lesson's code, with the model shown at
the top of the output (`qwen3:1.7b` on Ollama, at temperature 0). The runs were recorded on a
laptop CPU. **A rerun gives different model text, and sometimes different decisions**: even at
temperature 0, the numbers differ slightly between machines and between CPU and GPU, and a
small model's choices flip on such differences. On 9 December 2026 every lesson was run again
on a GPU machine. All of them ran; where the second run taught something the first didn't, the
page says so. Read an output as one sample, and the text around it for what to expect.
