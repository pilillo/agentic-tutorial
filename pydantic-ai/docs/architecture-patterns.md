---
title: "Architectural patterns for agents"
description: "How agents are triggered, how they reach users, how they're combined, and how they scale, with the PydanticAI features for each."
order: 17
---

# Architectural patterns for agents

The lessons show *what an agent can do*. This page is about *where it sits in a system*: what
starts it, who waits for it, how several agents work together, and how it copes with load. The
agent code barely changes between patterns. What changes is how it's started and where its result goes.

The page has five parts:

1. [Interaction patterns](#1-interaction-patterns): what triggers an agent and how results reach people
2. [The decoupled worker pattern](#2-the-decoupled-worker-pattern) in detail
3. [Composition patterns](#3-composition-patterns): how agents work together
4. [Scaling](#4-scaling): what limits throughput and how to handle it
5. [Compared with LangGraph and Flink Agents](#5-compared-with-langgraph-and-flink-agents)

Feature names refer to PydanticAI 2.79.

---

## 1. Interaction patterns

Two questions classify every agent deployment:

- **What starts it?** A person, an event, a schedule, or another agent.
- **Does anyone wait for the answer?** Synchronous (someone is waiting) or asynchronous (the result
  is delivered later).

| # | Pattern | Started by | Someone waits? | Typical uses |
|---|---|---|---|---|
| 1.1 | Chat | a person typing | yes, with streaming | support assistant, internal helpdesk |
| 1.2 | Embedded ("AI as a function") | a button, form or API call | yes, briefly | summarise, autofill, suggested reply |
| 1.3 | Voice / realtime | a person speaking | yes, live | phone agent, voice assistant |
| 1.4 | Queue and workers | a submitted job | no | document processing, email triage |
| 1.5 | Event-driven | a webhook, new email, upload, database change | no | auto-tag tickets, react to failed payments |
| 1.6 | Scheduled / batch | a timer | no | nightly digest, re-classify a catalogue |
| 1.7 | Long-running workflow | any of the above | no, may pause for days | approvals, onboarding, review cycles |
| 1.8 | Agent as a service | another agent or tool | depends on the caller | expose your tools to other assistants |

One agent can serve several patterns at once. The bookshop assistant could answer in chat (1.1),
process the order inbox (1.4), and send a weekly report (1.6), all using the same `Agent` object.

### 1.1 Chat

The user and the agent take turns; replies stream token by token.

- **Use when** the user explores, asks follow-up questions, or doesn't know exactly what they want.
- **PydanticAI:** `agent.run_stream(...)` with `message_history` ([lesson 6](06-chat-and-streaming.md)).
  `agent.to_web()` serves a ready-made web chat UI; `agent.to_cli()` a terminal chat.
  `pydantic_ai.ui` has adapters for the AG-UI protocol and the Vercel AI SDK, for connecting your
  own frontend.
- **Watch out for** history growing without limit ([lesson 13](13-short-term-memory.md)) and users
  waiting on slow multi-step answers: stream, and show which tool is running.

### 1.2 Embedded ("AI as a function")

No conversation: a feature in your app calls the agent once and uses the typed result.
"Summarise this ticket", "fill in this form from the PDF", "suggest a reply".

- **Use when** the task is well defined. This is the most common, and most underrated, pattern.
  Users often don't need to chat; they need a feature that does the right thing.
- **PydanticAI:** `await agent.run(...)` with a structured `output_type`, behind an ordinary API
  endpoint ([lesson 2](02-structured-output.md), [lesson 9](09-extraction.md)).
- **Watch out for** latency: users are waiting. Keep it to one or two model calls, or move it to a
  background job and show a spinner or a notification.

### 1.3 Voice / realtime

A live audio session: the user speaks, the agent answers aloud, and either can interrupt.

- **Use when** hands or eyes are busy (phone lines, driving, warehouses), or for accessibility.
- **PydanticAI:** `agent.realtime(...)` binds an agent's instructions and tools to a realtime
  model (`pydantic_ai.realtime` supports OpenAI, Google, Azure, ElevenLabs and xAI).
- **Watch out for** latency budgets under a second, which rule out long tool chains and slow
  models; and confirmations: users can't re-read what they agreed to.

### 1.4 Queue and workers

Work is submitted as a job; agent workers pick jobs up, process them, and store results. Nobody
waits. This is the pattern for decoupled, autonomous agents, covered in detail in
[the decoupled worker pattern](#2-the-decoupled-worker-pattern).

- **Use when** the work takes more than a few seconds, comes in bursts, or needs approvals.
- **PydanticAI:** `agent.run(...)` inside your worker; durable execution for long jobs.

### 1.5 Event-driven

Something happens elsewhere (an email arrives, a file is uploaded, a payment fails) and the agent
reacts. In practice the event becomes a job, so this is pattern 1.4 with an automatic trigger.

- **Use when** the input doesn't come from a person typing: inboxes, monitoring alerts, CRM changes.
- **Watch out for** event storms (one bug upstream, 10,000 events): put a queue between the event
  source and the agent, with a concurrency limit.

### 1.6 Scheduled / batch

A timer starts the agent over a batch of items: classify yesterday's tickets, write the weekly
summary, re-tag the catalogue.

- **Use when** results aren't urgent. Batch is the cheapest pattern.
- **PydanticAI:** the `BatchModelRequests` capability sends model requests through the provider's
  batch API, which is typically much cheaper but returns results hours later.

### 1.7 Long-running workflow with people in it

A process that spans hours or days, with steps waiting for people: a refund that needs a manager,
a contract that needs a review.

```mermaid
sequenceDiagram
    participant Agent
    participant Store as Saved state
    participant Human
    Agent->>Agent: work until a step needs a decision
    Agent->>Store: save history + pending request
    Agent->>Human: notify (Slack, email, admin screen)
    Note over Agent: process can stop or restart
    Human->>Store: approve / deny
    Store->>Agent: resume from saved history
    Agent->>Agent: continue to the end
```

- **PydanticAI:**
  - Pause and resume: `ApprovalRequired`, `DeferredToolRequests` and `DeferredToolResults`
    ([lesson 12](12-tool-permissions.md)); save the history with `result.all_messages_json()`.
  - `pydantic_ai.external_events`: a run waits until code elsewhere resolves a token, for example
    when a Slack reply, an email or a database row provides the answer.
  - Durable execution (`pydantic_ai.durable_exec`): integrations with Temporal, DBOS, Prefect and
    Hatchet record every model and tool call, so a run that crashes resumes from its last completed
    step instead of starting over.

### 1.8 Agent as a service

Your agent, or its tools, made available to other agents: an IDE assistant, a colleague's agent,
an internal platform.

- **PydanticAI:** MCP (`pydantic_ai.mcp`), the standard protocol for sharing tools between agents
  and applications. It works in both directions: your agent can use MCP servers as toolsets, and
  you can expose your tools as one.
- **Watch out for** permissions: a tool exposed to other agents is exposed to whoever controls
  them. Apply the layers from [lesson 12](12-tool-permissions.md) at the boundary.

### Channels

Separately from the pattern, results reach people through a **channel**: a chat widget, a CLI,
a voice line, email, Slack or Teams, a notification, or simply updated data in your app (a ticket
that is now tagged). Asynchronous patterns (1.4–1.7) need an explicit delivery step: decide where
the result goes and how people find out.

---

## 2. The decoupled worker pattern

Agents that run independently of users, polling for work, follow the same rules as any
distributed job system, plus a few that are specific to agents.

```mermaid
flowchart LR
    U[User / email / webhook] -->|submit| Q[(Job queue or jobs table)]
    Q -->|claim with lease| W1[Agent worker]
    Q -->|claim with lease| W2[Agent worker]
    W1 --> R[(Results)]
    W2 --> R
    W1 -.->|needs approval| H[Human inbox]
    H -.->|decision| Q
    Q -->|failed N times| D[(Dead-letter queue)]
    R -->|notify| N[Email / Slack / status page]
```

The agent call itself is one line: `await agent.run(job.input, deps=...)`. The engineering is
everything around it:

| Rule | Why | How |
|---|---|---|
| **Claim with a lease** | a worker can crash mid-job | the job reappears after a timeout: SQS visibility timeout, or `SELECT … FOR UPDATE SKIP LOCKED` with an expiry column in Postgres |
| **Make actions idempotent** | a job can run twice | use the job id as a deduplication key for side effects ("place order"). More important for agents than for normal code: the model may decide differently the second time |
| **Retry, then dead-letter** | rate limits and timeouts are normal; some jobs never succeed | retry transient errors with backoff; after N failures move the job aside for a person to inspect |
| **Checkpoint long runs** | redoing 10 finished steps after a crash wastes money and may repeat actions | durable execution (Temporal, DBOS, Prefect, Hatchet) |
| **Limit concurrency** | provider rate limits and budgets | `max_concurrency` on the agent, or a fixed number of workers |
| **Track status** | users and operators need to know where a job is | queued → running → waiting for approval → done / failed |
| **Deliver the result** | nobody is waiting on screen | webhook, email, Slack, status page, or update the record that triggered the job |
| **Cap each run** | an agent can loop | `UsageLimits` and `timeout=` per run; record the cost of each job |

### Why this pattern suits slow models

A 70-second answer is unusable in chat and irrelevant in a background job. Small local models,
like `qwen3:1.7b` on a laptop CPU in this series, are far more practical behind a queue than in
front of a user. The same applies to expensive steps such as thinking, multi-step tool chains and
evals: move them out of the user's way.

---

## 3. Composition patterns

How agents work together. Start with the simplest that works; each step down adds moving parts.

| Pattern | Shape | Use when | Lesson |
|---|---|---|---|
| **Single agent with tools** | one agent, several tools, the model decides the steps | the default; most tasks | [3](03-tools.md), [4](04-dependencies.md) |
| **Fixed pipeline** | your code calls agents in a fixed order (extract → check → reply) | the steps are always the same | [9](09-extraction.md), [14](14-long-term-memory.md) |
| **Routing** | a classifier picks one handler: an agent or plain code | requests fall into clear categories | [10](10-routing.md) |
| **Delegation** | an agent calls a specialist agent through a tool | the main agent decides if and when to ask | [7](07-multi-agent.md) |
| **Guarded agent** | checks before and after the agent, outside its control | anything user-facing | [11](11-guardrails.md), [12](12-tool-permissions.md) |
| **Cascade** | a small, cheap model first; escalate hard or uncertain cases to a larger one | high volume with a few hard cases | see below |
| **Human in the loop** | the agent proposes, a person approves | actions with real consequences | [12](12-tool-permissions.md) |

### Cascade: small model first

```mermaid
flowchart LR
    I[Request] --> S[Small model, e.g. local qwen3:1.7b]
    S --> C{Confident and passes checks?}
    C -->|yes, most traffic| OUT[Answer]
    C -->|no| L[Large API model] --> OUT
```

Most traffic is easy. A cascade lets a small, private, cheap model handle it, and sends only the
hard cases to an expensive model. "Confident" should be decided in code where possible:
validators passed, retrieval scores high, routing not `Escalate`. Measure the split and the
quality of both paths with evals ([lesson 16](16-evals.md)).

---

## 4. Scaling

PydanticAI is a library that runs inside your process, not a server. Scaling it is ordinary
service scaling; the model behind it is almost always the real limit.

### What PydanticAI gives you

- **One agent object serves everyone.** An `Agent` holds no per-request state; each run has its
  own `deps` and history. Create it once and share it across all requests.
- **Async from the ground up.** A run spends most of its time waiting for the model. With
  `await agent.run(...)` in an async server (e.g. FastAPI), one process keeps hundreds of runs in
  flight.
- **State outside the process.** Store histories with `result.all_messages_json()`, load them with
  `ModelMessagesTypeAdapter`. Any replica can continue any conversation, so you can add replicas
  freely.

### The real bottlenecks

| Bottleneck | Why | What helps |
|---|---|---|
| **Provider rate limits** | agents make several model requests per answer and resend the history each time | history trimming ([lesson 13](13-short-term-memory.md)), prompt caching, a smaller model for simple steps, batch for offline work |
| **Latency** | each tool round trip is another full model call | fewer steps, thinking only where needed ([lesson 3](03-tools.md#what-can-go-wrong)), streaming |
| **Self-hosted inference** | Ollama on a laptop CPU handles one request at a time | a GPU inference server built for concurrency (e.g. vLLM, SGLang) |
| **Slow tools** | blocking calls stall the event loop | async tools; plain functions run in a thread pool; `tool_timeout` |
| **Cost** | requests × steps × context size | `UsageLimits`, and evals to find the smallest model that's good enough |

A back-of-the-envelope example (illustrative numbers): an agent averaging 4 model requests per
answer with 3,000 input tokens each uses 12,000 input tokens per user message. A limit of 400,000
input tokens per minute then allows about 33 user messages per minute, however many servers you run.

### Built-in controls

| Control | Purpose |
|---|---|
| `Agent(max_concurrency=10)`, or `ConcurrencyLimit(max_running=10, max_queued=100)` | cap concurrent runs; with `max_queued`, overload is rejected instead of queued forever |
| `ConcurrencyLimiter` | share one limit between agents that use the same provider account |
| `limit_model_concurrency(model, ...)` | the same at the model level |
| `RetryOnModelErrors` capability | retry rate-limit and server errors |
| `ModelFallback` capability | switch to another model or provider when one fails |
| `Caching` capability | prompt caching for long, repeated instructions |
| `BatchModelRequests` capability | the provider's batch API for bulk work |
| `UsageLimits`, `timeout=`, `tool_timeout=` | stop runaway runs |
| `pydantic_ai.durable_exec` | survive crashes in long runs |

### A reference setup

```mermaid
flowchart TB
    subgraph Interactive
        C[Web / app clients] --> LB[Load balancer] --> API1[API replica: agent.run / run_stream]
        LB --> API2[API replica]
    end
    subgraph Background
        API1 -->|long or bulk work| Q[(Queue)]
        Q --> W[Agent workers]
    end
    API1 & API2 & W --> DB[(Histories, jobs, results)]
    API1 & API2 & W --> M[Model providers: primary + fallback]
    API1 & API2 & W -.-> O[Tracing: tokens, latency, errors per agent]
```

1. **Interactive:** async API replicas, history in a database, `max_concurrency` sized to your quota.
2. **Background:** a queue and workers ([the decoupled worker pattern](#2-the-decoupled-worker-pattern)), so spikes fill the
   queue instead of hitting rate limits.
3. **Resilience:** `RetryOnModelErrors` plus `ModelFallback` to a second provider.
4. **Monitoring:** PydanticAI emits OpenTelemetry traces (Logfire or any OpenTelemetry backend),
   so you can see which agent uses your quota and where time goes.

---

## 5. Compared with LangGraph and Flink Agents

PydanticAI agents are **stateless**: the agent keeps nothing between runs, and you store the
history. LangGraph keeps state per thread in a checkpointer, and Flink Agents keeps it per key
inside a streaming job, next to the code that uses it. That difference decides how each one
scales, what happens after a crash, and what you still have to build yourself.

The comparison has a chapter of its own, since it covers all three frameworks:
[Agent architectures: stateless, stateful, and what frameworks really give you](../../docs/architecture.md).

---

## Choosing a pattern

| Situation | Start with |
|---|---|
| The user needs the answer to continue | chat (1.1) or embedded (1.2) |
| The task is well defined | embedded (1.2), not chat |
| It takes more than ~10 seconds, or needs approval | queue and workers (1.4) with notifications |
| Input comes from systems, not people | event-driven (1.5) behind a queue |
| High volume, nobody waiting | batch (1.6) |
| Runs last minutes to days and must survive restarts | long-running workflow (1.7) with durable execution |
| Other agents or tools need your capabilities | agent as a service (1.8) via MCP |
| Most requests are easy, a few are hard | cascade (composition patterns) |

**Back to:** [the series index](index.md)
