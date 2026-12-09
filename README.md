# Agentic tutorial

Learn to build LLM agents in two ways: inside a service with **PydanticAI**, and inside a
streaming job with **Apache Flink Agents**. The repository holds two independent projects, one
per framework. Both run on a local Ollama model, so you don't need an API key.

| Track | Folder | When an agent runs | Status |
|---|---|---|---|
| PydanticAI | [pydantic-ai-tutorial/](pydantic-ai-tutorial/README.md) | a request, job or chat turn, in your own process | 16 lessons with guides and offline tests |
| Flink Agents | [flink-agents/](flink-agents/README.md) | every event of a stream (Kafka), spread across a Flink cluster | one log-triage agent in four apps (YAML, Python API, windowed, Java), with tests, evals and a Kubernetes deployment |

**Start with PydanticAI.** It teaches the core ideas (tools, structured output, memory,
guardrails, evals) without any infrastructure. Then move to Flink Agents to see the same ideas
applied to a stream.

## Stateless vs stateful agents

The two tracks differ most in **where an agent's memory lives between runs**:

- **Stateless (PydanticAI, and LangGraph deployments).** The process keeps nothing. Each run loads
  its history from a database and writes it back. You scale by adding replicas. Ordering, two
  messages for the same session arriving at once, and consistency after a crash are up to you.
- **Stateful (Flink Agents).** Events are partitioned by key, and each key's memory lives with the
  worker that owns it: Flink keyed state, held in RocksDB when it outgrows memory. Flink
  checkpoints it together with the input position. You get one writer per key, ordering, and
  consistent recovery. In return you run a Flink cluster.

The model call takes seconds either way, so stateful isn't about speed. It pays off when events
come in large numbers from machines and need memory per key, and when most of them should be
filtered, windowed or deduplicated before any model sees them.

**Read next: [Agent architectures](docs/architecture.md).** It covers why Flink uses RocksDB,
the four ways frameworks handle state (library, checkpointed graph, durable execution, stream),
what PydanticAI, LangGraph and Flink Agents really offer, scalability limits, and patterns that
combine them.

**Then: [Running agents in production](docs/production-concerns.md).** What no framework solves
for you: versioning, replays and state migrations, prompt injection with nobody watching, slow
models and poison events, event time, cost and observability, and evaluating agents that nobody
talks to.

## How the concepts map

| Concept | PydanticAI (lesson) | Flink Agents |
|---|---|---|
| Agent | `Agent(model, instructions)` (1) | an `Agent` class or `agent.yaml`: Resources and Actions linked by events |
| Run | `agent.run_sync(...)` | one `InputEvent` per stream record, ended by an `OutputEvent` |
| Tools | `@agent.tool_plain` (3) | `@tool` + the built-in `tool_call_action` |
| Structured output | `output_type=Model` (2) | parsing the `ChatResponseEvent` in a custom Action |
| Short-term memory | `message_history`, `ProcessHistory` (6, 13) | `ctx.short_term_memory`: Flink keyed state per record key |
| Routing / guardrails | `output_type=[A, B]`, hooks (10, 11) | more Actions and events in the graph |
| Testing | `TestModel`, `FunctionModel` (8) | decisions in plain functions; actions tested with a fake `RunnerContext` |
| State between runs | you store it (database) | keyed state (heap, RocksDB, ForSt), checkpointed with the input offsets |
| Scaling | stateless workers behind a queue | Flink parallelism, partitioned by key |

## Layout

```text
pydantic-ai-tutorial/  project 1: uv (Python ≥ 3.11); lessons/, docs/, tests/
flink-agents/          project 2: python/ (uv, Python < 3.13, needs a JDK), java/ (Maven, JDK 17), deploy/k8s/ (kind)
docs/                  architecture.md, production-concerns.md + production/ (7 pages): compare the two
.claude/skills/        flink-agents-dev: Claude Code skill for writing Flink Agents code
```

The two folders are **independent projects**. They share no code, dependencies or build: each has
its own README, lock files, tests and `.gitignore`. Run a project's commands from inside its
folder. The root holds only what compares them.
