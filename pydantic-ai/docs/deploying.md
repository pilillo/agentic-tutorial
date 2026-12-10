---
title: "Deploying PydanticAI agents"
description: "The PydanticAI features for each deployment pattern, the built-in controls for load and failure, and a reference setup."
order: 17
---

# Deploying PydanticAI agents

[Where an agent sits in a system](../../docs/deployment-patterns.md) describes the deployment
patterns without a framework: chat, embedded, queue and workers, long-running workflows, and how
an agent scales. This page is the PydanticAI side: which features serve each pattern, the
built-in controls for load and failure, and a reference setup. Feature names refer to
PydanticAI 2.79.

## The patterns in PydanticAI

| Pattern | PydanticAI |
|---|---|
| Chat | `agent.run_stream(...)` with `message_history` ([lesson 6](06-chat-and-streaming.md)); trim the history ([lesson 13](13-short-term-memory.md)). `agent.to_web()` serves a ready-made web chat UI, `agent.to_cli()` a terminal chat; `pydantic_ai.ui` has adapters for the AG-UI protocol and the Vercel AI SDK |
| Embedded | `await agent.run(...)` with a structured `output_type`, behind an ordinary API endpoint ([lesson 2](02-structured-output.md), [lesson 9](09-extraction.md)) |
| Voice, realtime | `agent.realtime(...)` binds an agent's instructions and tools to a realtime model (`pydantic_ai.realtime` supports OpenAI, Google, Azure, ElevenLabs and xAI) |
| Queue and workers, event-driven | `await agent.run(job.input, deps=...)` inside your worker; durable execution for long jobs |
| Scheduled, batch | the `BatchModelRequests` capability sends model requests through the provider's batch API |
| Long-running workflow | pause and resume with `ApprovalRequired`, `DeferredToolRequests` and `DeferredToolResults` ([lesson 12](12-tool-permissions.md)), saving the history with `result.all_messages_json()`; `pydantic_ai.external_events` lets a run wait until code elsewhere resolves a token (a Slack reply, an email, a database row); `pydantic_ai.durable_exec` integrates Temporal, DBOS, Prefect and Hatchet, so a crashed run resumes from its last completed step |
| Agent as a service | MCP (`pydantic_ai.mcp`) in both directions: use MCP servers as toolsets, or expose your tools as one. Apply the layers of [lesson 12](12-tool-permissions.md) at the boundary |

## Scaling

PydanticAI is a library that runs inside your process, not a server:

- **One agent object serves everyone.** An `Agent` holds no per-request state; each run has its
  own `deps` and history. Create it once and share it across all requests.
- **Async from the ground up.** With `await agent.run(...)` in an async server (FastAPI, for
  example), one process keeps hundreds of runs in flight.
- **State outside the process.** Store histories with `result.all_messages_json()` and load them
  with `ModelMessagesTypeAdapter`. Any replica can continue any conversation, so you can add
  replicas freely.

## Built-in controls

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

## A reference setup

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

1. **Interactive:** async API replicas, history in a database, `max_concurrency` sized to your
   quota.
2. **Background:** a queue and workers
   ([the decoupled worker pattern](../../docs/deployment-patterns.md#the-decoupled-worker-pattern)),
   so spikes fill the queue instead of hitting rate limits.
3. **Resilience:** `RetryOnModelErrors` plus `ModelFallback` to a second provider.
4. **Monitoring:** PydanticAI emits OpenTelemetry traces (Logfire or any OpenTelemetry backend),
   so you can see which agent uses your quota and where time goes
   ([observability](../../docs/evaluation/01-observability.md)).

**Back to:** [the series index](index.md)
