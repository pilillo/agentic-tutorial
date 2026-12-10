# Getting started

The three projects are independent: each has its own dependencies, its own tests and its own
lessons. Set up only the ones you want to try. For each one, the order is the same: install, run
the tests (they need no model, so if they pass, the setup works), then run a first lesson.

## What you need

| | For | Notes |
|---|---|---|
| Python 3.11 and [uv](https://docs.astral.sh/uv/) | all three projects | uv creates each project's environment from its lock file |
| [Ollama](https://ollama.com) with `qwen3:1.7b` | real-model runs | `ollama pull qwen3:1.7b`; free and local. Every lesson also runs offline with a test model |
| A JDK (17) | Flink Agents | the lessons run real Flink jobs on a local MiniCluster |
| Docker | the book, the sandbox, the Kubernetes deployment | optional for the lessons |

A hosted model works too: set `MODEL` to it (for example `anthropic:claude-sonnet-5-5`) and its
API key in the environment.

```bash
git clone https://github.com/pilillo/agentic-tutorial.git
cd agentic-tutorial
ollama pull qwen3:1.7b
```

The harness of Part I needs nothing but Python: `python3 foundations/harness.py`.

## PydanticAI

```bash
cd pydantic-ai
uv sync
uv run pytest -q                                              # offline
MODEL=ollama:qwen3:1.7b uv run python -m lessons.l01_hello_agent
MODEL=test uv run python -m lessons.l01_hello_agent           # offline: placeholder answers
```

`MODEL=test` uses PydanticAI's `TestModel`, which calls every tool and returns placeholder data
that fits the schema: good for checking the plumbing, meaningless as answers. `THINKING=off`
makes `qwen3` much faster, and worse at multi-step tool use.

Small local models differ in what they can do. `qwen3:1.7b` makes real tool calls; smaller
models such as `qwen2.5-coder:1.5b` write the call as text instead. A structured answer alone is
reliable even at 1.5B; tools *and* a structured answer in the same run is the hard case, which
[lesson 17](../pydantic-ai/docs/17-oncall.md) and the [evaluation chapters](evaluation/02-error-analysis.md)
measure. Lessons 14 and 15 also need an embedding model: `ollama pull nomic-embed-text`.

## LangGraph

```bash
cd langgraph
uv sync
uv run pytest -q                                              # offline, under a second
uv run python -m lessons.l01_graph_basics                     # no model needed
uv run python -m lessons.l03_llm_structured                   # qwen3:1.7b on Ollama
MODEL=test uv run python -m lessons.l03_llm_structured        # offline
```

The first two lessons need no model at all: a graph is state, nodes and edges, and a model call
is just one kind of node.

## Flink Agents

```bash
cd flink-agents/python
uv sync
export JAVA_HOME=/path/to/jdk-17
uv run pytest -q                                              # includes two MiniCluster jobs
uv run python -m flink_lessons.l01_workflow_agent             # no model needed
```

Flink runs Python inside the JVM, which is particular about the Python it embeds: use a system or
pyenv Python 3.11, as [the log-triage application](../flink-agents/README.md#run-locally-minicluster)
explains. The first lesson needs no model; from lesson 2 on, the lessons call `qwen3:1.7b` on
Ollama. On a laptop CPU each real-model lesson takes a minute or two.

## What to skip until later

- **Hosted models, API keys:** the whole book runs on a local model.
- **Kafka, Kubernetes, Java:** only the log-triage application and the pipeline use them; the
  Flink lessons run on a local MiniCluster.
- **The pipeline** ([Part VI](pipeline.md)) runs all three projects together; read it after a few
  lessons of each.
- **Reasoning (`THINKING`, `THINK`):** off by default. It makes small models slower, and helps
  only some lessons.

To get going quickly: [the agent loop](agent-harness.md) and [do you need an agent?](agent-or-not.md), then the first five lessons of the
framework that fits your problem.
