# Introduction

This book is for developers who want to build agents with a language model and need to choose
a framework. It covers three, each with a different idea of what an agent is:

- **PydanticAI** treats an agent as a typed function: a model, instructions, tools and an
  output type, called from your code and finished when it returns.
- **LangGraph** treats an agent as a graph of steps with saved state: it can stop to wait for a
  person, survive a crash, and continue days later from where it stopped.
- **Flink Agents** treats an agent as a step in a data stream: it runs for every event, with
  per-key state, and recovers through Flink's checkpoints.

All three are taught the same way, one component per chapter. Each chapter is a lesson with
runnable code: the idea, the key code, the output of a real run, what goes wrong, and things
to try. The outputs are from real runs on a laptop with a small local model (`qwen3:1.7b` on
Ollama), including the failures. A small model makes the weak points easy to see. Each output is one
sample: rerun a lesson and the model's text changes, and sometimes its decisions do too.
Which findings are likely to change with a stronger model, and which don't depend on the model at
all, is summed up in Part VI.

The book teaches agents, and much of its own evidence argues for using as little agent as a task
allows. Over and over, the parts that held were decided in code, and the parts that went wrong
were left to the model. So the book also asks when not to build an agent: a rule, a single model
call or a fixed workflow is often the better answer, and the chapter after the agent loop is about
telling them apart.

## How the book is organized

- **Part I, How agents work** builds an agent loop from scratch without a framework, shows how a long run is kept within the
  model's context, asks when
  an agent is the right tool at all, adds approval, a sandbox and several agents to it, then looks at where agents sit in a system and
  where their state lives. The rest of the book refers back to it.
- **Part II, Getting started** sets up the three projects and runs a first agent in a few
  minutes.
- **Parts III to V** cover the frameworks one at a time: PydanticAI around a bookshop
  assistant, LangGraph around incident response, Flink Agents around log triage. Part V opens
  with a short primer on how Flink runs a job, for readers new to Flink. Each lesson ends with
  an "In the other frameworks" section.
- **Part VI, Comparing the frameworks** puts the three side by side, looks at the managed
  platforms that run agents for you, then joins the three into one pipeline: Flink Agents
  triages a log stream, LangGraph handles the incidents it opens, and PydanticAI answers
  questions about them.
- **Part VII, Running agents in production** covers what no framework solves for you: replay,
  untrusted input, failures, time, observability and cost, evaluating stream agents live, shared
  tools and sandboxes.
- **Part VIII, Evaluating agents** is the evaluation method, offline: it traces an agent's runs
  and measures it: a dataset, error
  analysis, a failure taxonomy, PASS/FAIL criteria, an LLM judge checked against human labels,
  and pass rates. It ends with related work on evaluation tools and research.
- **The appendices** have a glossary of the terms the frameworks use differently, the
  PydanticAI cheat sheet, and the full source of the Part I harness.
  The lessons' code is in the repository; the chapters quote the parts they discuss, and tests
  keep those quotes identical to the files.

To get started quickly, read "The agent loop" and "Do you need an agent?", then Part II, then the first five lessons of
whichever framework fits your problem. Part VI helps you decide which one that is.

## Running the code

The code is at <https://github.com/pilillo/agentic-tutorial>:

```bash
git clone https://github.com/pilillo/agentic-tutorial.git
cd agentic-tutorial
```

It is one repository with an independent project per framework (`pydantic-ai/`,
`langgraph/`, `flink-agents/`), plus the harness in `foundations/`. Each project has its own dependencies and tests. Paths in this
book, such as `langgraph/lessons/l07_human_in_the_loop.py`, are relative to the repository root.
You need:

- [uv](https://docs.astral.sh/uv/) for the Python projects
- [Ollama](https://ollama.com) with `qwen3:1.7b` for the real-model runs; every lesson also
  runs offline with a test model
- for Flink Agents, JDK 17 and Docker (for the Kafka lesson)

Each project's tests run without a model in a few seconds. That's the quickest way to check a
setup.
