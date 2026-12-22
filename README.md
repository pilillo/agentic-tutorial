# Agentic tutorial

Learn to build LLM agents with three frameworks that work in different ways:
**PydanticAI** inside a service, **LangGraph** as a checkpointed workflow, and **Apache Flink
Agents** inside a streaming job. Each has its own independent project, with lessons that
cover its components one at a time. Together they form **one pipeline**: each framework handles
the stage it is best at. Everything runs on a local Ollama model, so you don't need an API key.

| Track | Folder | When an agent runs | Lessons | Its stage in the pipeline |
|---|---|---|---|---|
| PydanticAI | [pydantic-ai/](pydantic-ai/README.md) | a request, job or chat turn, in your own process | [17](pydantic-ai/docs/index.md) (a bookshop assistant, then the on-call assistant) | answers the on-call engineer's questions |
| LangGraph | [langgraph/](langgraph/README.md) | a workflow that saves every step, pauses for people, resumes after crashes | [14 + capstone](langgraph/docs/index.md) | diagnoses each incident, waits for approval, acts once |
| Flink Agents | [flink-agents/](flink-agents/README.md) | every event of a stream (Kafka), spread across a Flink cluster | [14](flink-agents/docs/index.md) + the log-triage apps (YAML, Python, windowed, Java, Kubernetes) | triages the log stream, opens incidents |

## The pipeline

```text
log stream ─▶ Flink Agents ─────────▶ LangGraph ───────────────────▶ PydanticAI
              triage every record,     one thread per incident:        on-call chat: answers
              keyed by service,        diagnose, propose a fix,        only from the records,
              open incidents           pause for approval, act once    every cited id checked
```

[`pipeline/run_local.sh`](pipeline/run_local.sh) runs all three. [The pipeline page](docs/pipeline.md)
explains why each stage uses the framework it does, the files the stages exchange, and the
output of a full run. Each project also runs on its own, on the
[sample files](pipeline/samples/) the other stages produced.

## Where to start

- **How an agent works:** [the agent loop](docs/agent-harness.md), one step at a time with a
  real model, in plain Python with no framework; [context](docs/agent-context.md): keeping a long
  run within the model's window; [do you need an agent?](docs/agent-or-not.md);
  then [controlling what an agent may
  do](docs/agent-control.md): approval and sandboxes; [several agents](docs/multi-agent.md): the
  multi-agent patterns on the same loop. Every framework here is that loop plus the missing
  pieces.
- **New to agents:** the [PydanticAI lessons](pydantic-ai/docs/index.md). The core ideas (tools,
  structured output, memory, guardrails, evals) without any infrastructure.
- **Comparing frameworks:** [What each framework provides](docs/frameworks.md). The same concept
  across the three, linked to the lesson that shows it; what only one of them does; what the runs
  showed; and where OpenAI Agents SDK, CrewAI, Microsoft Agent Framework, Google ADK, LlamaIndex
  Workflows and Temporal fit.
- **Then the other two tracks,** lesson by lesson. Every lesson page ends with "In the other
  frameworks".
- **Evaluating agents:** [observing an agent](docs/evaluation/01-observability.md) with
  OpenTelemetry traces, then [from failures to pass rates](docs/evaluation/02-error-analysis.md):
  error analysis, a failure taxonomy, PASS/FAIL criteria and an LLM judge checked against human
  labels. [Related work](docs/evaluation/03-related-work.md) maps the tools and research.

## The book

All of the above also reads as one book, built as Markdown → LaTeX → PDF. CI rebuilds it on
every push to main and publishes it with the site: **[download the PDF](https://pilillo.github.io/agentic-tutorial/agentic-tutorial.pdf)**.
To build it yourself:

```bash
book/build.sh            # needs only Docker; writes book/out/agentic-tutorial.pdf
book/build.sh --check    # also fails on broken links, missing glyphs, undefined references
```

The pages stay the only source. [`book/contents.txt`](book/contents.txt) is the reading order,
one page per line; [`book/chapters/`](book/chapters/) holds the introduction and the short
openings of the parts. The toolchain is pinned in [`book/Dockerfile`](book/Dockerfile) (pandoc
3.14, TeX Live 2026, LuaLaTeX) and mermaid-cli 12.0.1 for the diagrams, so the build is the same
on any machine. The intermediate LaTeX is kept in `book/build/agentic-tutorial.tex`.

## Practice questions

[`trainer/`](trainer/) ([try it](https://pilillo.github.io/agentic-tutorial/trainer/)) is a one-page study tool for the book, in the style of a certification
trainer: 257 multiple-choice questions over 16 topics, in ten-question sprints with an
explanation that links to the section that teaches each answer, spaced repetition for misses, a
60-question timed mock exam scored per topic, and a cheat sheet per topic that lists its
chapters. Open [`trainer/index.html`](trainer/index.html) in a browser; nothing to install.

```bash
python3 trainer/build.py          # rebuild index.html after editing trainer/questions/*.json
python3 trainer/build.py --check  # fails on a dead chapter link or a stale index.html
```

## Stateless vs stateful agents

The frameworks differ most in **where an agent's memory lives between runs**:

- **Stateless (PydanticAI).** The process keeps nothing. Each run loads its history from a
  database and writes it back. You scale by adding replicas. Ordering, two messages for the same
  session arriving at once, and consistency after a crash are up to you.
- **Checkpointed (LangGraph).** Still a library in your process, but every step of a run is saved
  to a checkpointer (SQLite, Postgres). A run can pause for days and resume in another process.
  Concurrency on one thread and restarting dead runs are still up to you.
- **Stateful (Flink Agents).** Events are partitioned by key, and each key's memory lives with the
  worker that owns it: Flink keyed state, held in RocksDB when it outgrows memory. Flink
  checkpoints it together with the input position. You get one writer per key, ordering, and
  consistent recovery. In return you run a Flink cluster.

The model call takes seconds either way, so state isn't about speed. Flink pays off when events
come in large numbers from machines and need memory per key, and when most of them should be
filtered, windowed or deduplicated before any model sees them. LangGraph pays off when a process
has to wait: for a person, a deploy, another system.

**Read next: [Agent architectures](docs/architecture.md).** Why Flink uses RocksDB, the four ways
frameworks handle state (library, checkpointed graph, durable execution, stream), scalability
limits, and patterns that combine them.

**Then: [Running agents in production](docs/production-concerns.md).** What no framework solves
for you: versioning, replays and state migrations, prompt injection with nobody watching, slow
models and poison events, event time, cost and observability, and evaluating agents that nobody
talks to.

## Layout

```text
pydantic-ai/     project 1: uv (Python ≥ 3.13); lessons/, docs/, tests/
langgraph/       project 2: uv (Python ≥ 3.11); lessons/, incident_response/, docs/, tests/
flink-agents/    project 3: python/ (uv, Python < 3.13, needs a JDK), java/ (Maven, JDK 17), deploy/k8s/ (kind), docs/
pipeline/        samples/ (the files the stages exchange, from real runs), run_local.sh
foundations/     harness.py: an agent loop without a framework (standard library only); escalation.py:
                 a person approves actions; sandbox.py: model-written code in a locked-down container;
                 multi_agent.py: agent as a tool, handoff, parallel, evaluator-optimizer, plan then execute
docs/            agent-harness.md, agent-context.md, agent-or-not.md, agent-control.md, multi-agent.md, deployment-patterns.md,
                 getting-started.md,
                 frameworks.md, managed-platforms.md, cloud-sdks.md, architecture.md, glossary.md,
                 pipeline.md, production-concerns.md,
                 production/ (8 pages), evaluation/ (observability, error analysis, related work)
book/            build.sh, contents.txt, chapters/: the docs as one PDF book
trainer/         index.html: practice questions on the book, built from questions/*.json by build.py
.claude/skills/  flink-agents-dev: Claude Code skill for writing Flink Agents code
```

The three folders are **independent projects**. They share no code, dependencies or build: each
has its own README, lock files, tests and `.gitignore`. Run a project's commands from inside its
folder. The stages exchange only files (or Kafka topics), and each project's tests check that it
can read the [sample files](pipeline/samples/). The root holds what compares and connects them.

Every code block in the docs is copied from code that runs, by
[`docs/sync_excerpts.py`](docs/sync_excerpts.py); each project's tests fail if a copy is stale.
