---
title: "Building streaming agents with Flink Agents: a hands-on series"
description: "From a first Workflow Agent to tools, memory, retrieval, durable execution and MCP, each lesson a real Flink job."
order: 0
---

# Building streaming agents with Flink Agents

Each lesson is a **real Flink job** on a local MiniCluster, in
[`python/src/flink_lessons/`](../python/src/flink_lessons/), working on the same six log lines as
the [log-triage apps](../README.md). Each page gives the concept, the code (copied from the
lesson by a script), real output on `qwen3:1.7b`, what went wrong while building it, and **how
PydanticAI and LangGraph do the same thing**.

The log-triage apps are the capstone: lessons 1–13 put together, in YAML, Python and Java, with a
Kubernetes deployment. Their output feeds the [LangGraph incident-response workflow](../../langgraph/docs/15-incident-response.md):
see [the pipeline](../../docs/pipeline.md).

```bash
cd python
uv run python -m flink_lessons.l01_workflow_agent      # every lesson: python -m flink_lessons.<file>
uv run pytest -q                                       # includes two end-to-end jobs (needs JAVA_HOME)
```

New to Flink? [How Flink runs a job](00-flink-in-brief.md) explains the JobManager,
TaskManagers, keys, checkpoints and savepoints that the lessons rely on.

## The lessons

**The agent**

1. [A Workflow Agent](01-workflow-agent.md): actions, events, runs, keys (no model)
2. [Chat models and prompts](02-chat-models-and-prompts.md): resources and the request/response events
3. [Structured output](03-structured-output.md): `OutputSchema`, and `await ctx.chat` in async actions
4. [Tools](04-tools.md): `@tool` and the built-in tool action, and what a failed call looks like
5. [The prebuilt ReAct agent](05-react-agent.md): against the Workflow Agent
6. [Events and branching](06-events-and-branching.md): custom events, CEL trigger conditions

**State and the outside world**

7. [Memory](07-memory.md): sensory, short-term (keyed state), long-term (Mem0, per job and key), and where each lives
8. [Retrieval](08-retrieval.md): embeddings, Chroma, the built-in retrieval action
9. [Durable execution](09-durable-execution.md): crash after a side effect, replay, Kafka action store
10. [The agent inside a Flink job](10-datastream-and-windows.md): filter before, aggregate after, windows
11. [MCP](11-mcp.md): tools and prompts from an MCP server

**Running it**

12. [Observability](12-observability.md): metrics and the trace log
13. [Testing](13-testing.md): fake contexts, and the whole job with a scripted model
14. [YAML, Python and Java](14-yaml-python-java.md): the log-triage apps side by side

## Not covered

Flink Agents 0.4.0 also has **subagents**, **decision models** and runtime **skills** (with a
`bash` tool). They aren't in these lessons because they weren't run here; the upstream examples are
in the installed package (`flink_agents/examples/` and `flink_agents/e2e_tests/`). The skills'
`bash` tool runs commands on the TaskManager with only an allowlist: see
[production page 7](../../docs/production/07-shared-tools.md) before enabling it.

## About the output shown

Every output on these pages comes from a real run of the lesson's code, with the model shown at
the top of the output (`qwen3:1.7b` on Ollama, at temperature 0). The runs were recorded on a
laptop CPU. **A rerun gives different model text, and sometimes different decisions**: even at
temperature 0, the numbers differ slightly between machines and between CPU and GPU, and a
small model's choices flip on such differences. On 9 December 2026 every lesson was run again
on a GPU machine. All of them ran; where the second run taught something the first didn't, the
page says so. Read an output as one sample, and the text around it for what to expect.
