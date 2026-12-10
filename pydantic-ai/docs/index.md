---
title: "Building agents with PydanticAI: a hands-on series"
description: "From a first agent to guardrails, memory, retrieval and evals, all around one bookshop assistant."
order: 0
---

# Building agents with PydanticAI

This series builds one app, an AI assistant for a small bookshop, and adds one idea per
lesson. Every lesson is a runnable file in [`lessons/`](../lessons/), and every page here
explains it: the concept, the key code, real output, what goes wrong, and exercises.

**New to PydanticAI?** Start with the [5-minute quick start](00-quickstart.md), and keep the
[cheat sheet](cheatsheet.md) open while you read.

## Reading paths

| You want to… | Read |
|---|---|
| Get something working today | [Quick start](00-quickstart.md) → lessons 1–3 |
| Understand the core API properly | Lessons 1–8 (about an hour) |
| Build something for real users | Lessons 9–16, especially 11, 12 and 14 |
| Pick a model for your use case | [Lesson 16](16-evals.md), then rerun it with your candidates |

## The lessons

**Foundations**

1. [Your first agent](01-hello-agent.md): model, instructions, run, result
2. [Structured output](02-structured-output.md): get typed objects back instead of text
3. [Tools](03-tools.md): let the model call your functions
4. [Dependencies](04-dependencies.md): per-run state without globals
5. [Retries and validation](05-retries-and-validation.md): business rules the model must follow
6. [Chat and streaming](06-chat-and-streaming.md): conversations and token-by-token output
7. [Multiple agents](07-multi-agent.md): one agent delegating to another
8. [Testing](08-testing.md): test agents without calling an LLM

**Production patterns**

9. [Extraction](09-extraction.md): messy emails, PDFs and images into clean data
10. [Routing](10-routing.md): classify first, then hand off
11. [Guardrails](11-guardrails.md): input and output checks the model can't bypass
12. [Tool permissions and approval](12-tool-permissions.md): who may do what, and a human in the loop
13. [Short-term memory](13-short-term-memory.md): keep long conversations within budget
14. [Long-term memory](14-long-term-memory.md): remember users across sessions, safely
15. [Retrieval (RAG)](15-rag.md): answer from your documents, with checked citations
16. [Evals](16-evals.md): measure an agent instead of eyeballing it

**Putting agents into a system**

17. [The on-call assistant](17-oncall.md): the last stage of the repository's
    [pipeline](../../docs/pipeline.md), answering questions about incidents that Flink Agents
    opened and LangGraph resolved
18. [Observing an agent](../../docs/evaluation/01-observability.md): every run as an OpenTelemetry
    trace, with tool calls, retries, reasoning, tokens and cost
19. [From failures to pass rates](../../docs/evaluation/02-error-analysis.md): a dataset, error
    analysis, a failure taxonomy, PASS/FAIL criteria, an LLM judge checked against human labels

- [Deploying PydanticAI agents](architecture-patterns.md): the PydanticAI features for each
  deployment pattern (chat, embedded, voice, queues, schedules, workflows), the built-in controls
  for load and failure, and a reference setup. The patterns themselves, without a framework, are in
  [where an agent sits in a system](../../docs/deployment-patterns.md)

## About the output shown

Every output on these pages comes from a real run, labelled with the model that produced it.
Most were run on `qwen2.5-coder:1.5b-instruct`, a tiny model on a laptop CPU, which is
useful because it makes the typical failures easy to see. A larger model makes fewer mistakes,
but the same kinds. On 9 December 2026 every lesson was run again with `qwen3:1.7b` on a GPU
machine: all of them ran, and the text differed, as it does from run to run. Read an output as
one sample.
