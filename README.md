# Agentic tutorial

Learn to build LLM agents in two ways: inside a service with **PydanticAI**, and inside a
streaming job with **Apache Flink Agents**. Both tracks run on a local Ollama model, so you
don't need an API key.

| Track | Folder | When an agent runs | Status |
|---|---|---|---|
| PydanticAI | [pydantic-ai/](pydantic-ai/README.md) | a request, job or chat turn, in your own process | 16 lessons with guides and offline tests |
| Flink Agents | [flink-agents/](flink-agents/README.md) | every event of a stream (Kafka), spread across a Flink cluster | scaffold: one log-triage agent defined three ways (YAML, Python, Java); the agent logic is still TODO |

**Start with PydanticAI.** It teaches the core ideas (tools, structured output, memory,
guardrails, evals) without any infrastructure. Then move to Flink Agents to see the same ideas
applied to a stream.
[Architectural patterns, part 5](pydantic-ai/docs/architecture-patterns.md#5-compared-with-langgraph-and-flink-agents)
explains when to use each one.

## How the concepts map

| Concept | PydanticAI (lesson) | Flink Agents |
|---|---|---|
| Agent | `Agent(model, instructions)` (1) | an `Agent` class or `agent.yaml`: Resources and Actions linked by events |
| Run | `agent.run_sync(...)` | one `InputEvent` per stream record, ended by an `OutputEvent` |
| Tools | `@agent.tool_plain` (3) | `@tool` + the built-in `tool_call_action` |
| Structured output | `output_type=Model` (2) | parsing the `ChatResponseEvent` in a custom Action |
| Short-term memory | `message_history`, `ProcessHistory` (6, 13) | `ctx.short_term_memory`: Flink keyed state per record key |
| Routing / guardrails | `output_type=[A, B]`, hooks (10, 11) | more Actions and events in the graph |
| Testing | `TestModel`, `FunctionModel` (8) | scaffold checks only (to do) |
| Scaling | stateless workers behind a queue | Flink parallelism, partitioned by key |

## Layout

```text
pydantic-ai/     uv project (Python ≥ 3.11): lessons/, docs/, tests/
flink-agents/    python/ (uv, Python < 3.13, needs a JDK), java/ (Maven, JDK 17), deploy/k8s/ (kind)
.claude/skills/  flink-agents-dev: Claude Code skill for writing Flink Agents code
```

Each track is its own project with its own dependencies. Run its commands from inside its folder.
