# Where an agent sits in a system

The chapters so far look at one run: the loop, the controls around it, several agents working on
one task. This chapter is about *where the agent sits in a system*: what starts it, who waits for
it, how its result reaches people, and how it copes with load. The agent's code barely changes
between these patterns. What changes is how it's started and where its result goes.

## What starts it, and who waits

Two questions classify every agent deployment:

- **What starts it?** A person, an event, a schedule, or another agent.
- **Does anyone wait for the answer?** Synchronous (someone is waiting) or asynchronous (the
  result is delivered later).

| Pattern | Started by | Someone waits? | Typical uses |
|---|---|---|---|
| Chat | a person typing | yes, with streaming | support assistant, internal helpdesk |
| Embedded ("AI as a function") | a button, form or API call | yes, briefly | summarise, autofill, suggested reply |
| Voice, realtime | a person speaking | yes, live | phone agent, voice assistant |
| Queue and workers | a submitted job | no | document processing, email triage |
| Event-driven | a webhook, a new email, an upload, a database change, a log line | no | tag tickets, react to failed payments, triage logs |
| Scheduled, batch | a timer | no | nightly digest, re-classify a catalogue |
| Long-running workflow | any of the above | no, may pause for days | approvals, onboarding, review cycles |
| Agent as a service | another agent or tool | depends on the caller | expose your tools to other assistants |

One agent can serve several patterns at once: the same on-call assistant could answer in chat,
process alerts from a queue, and send a weekly report.

**Chat.** The user and the agent take turns; replies stream token by token. Use it when the user
explores, asks follow-up questions, or doesn't know exactly what they want. Watch the history,
which grows with every turn (see the scratchpad in [the agent loop](agent-harness.md)), and the
wait on slow multi-step answers: stream, and show which tool is running.

**Embedded.** No conversation: a feature in your app calls the agent once and uses the typed
result. "Summarise this ticket", "fill in this form from the PDF", "suggest a reply". This is the
most common pattern, and the most underrated: users often don't need to chat, they need a feature
that does the right thing. Users are waiting, so keep it to one or two model calls, or move it to
a background job.

**Voice, realtime.** A live audio session: the user speaks, the agent answers aloud, and either can
interrupt. Use it when hands or eyes are busy (phone lines, driving, warehouses), or for
accessibility. Latency budgets under a second rule out long tool chains and slow models, and users
can't re-read what they agreed to.

**Queue and workers.** Work is submitted as a job; agent workers pick it up, process it and store
the result. Nobody waits. Use it when the work takes more than a few seconds, comes in bursts, or
needs approvals. It is the subject of the next section.

**Event-driven.** Something happens elsewhere and the agent reacts. Usually the event becomes a
job, so this is the queue with an automatic trigger. Watch out for event storms (one bug upstream,
10,000 events): put a queue between the source and the agent, with a concurrency limit. When the
events are a stream and the agent needs state per key (per service, per user, per device), this
becomes a stream agent, the subject of [stateless and stateful agents](architecture.md).

**Scheduled, batch.** A timer starts the agent over a batch of items: classify yesterday's tickets,
write the weekly summary. Use it when results aren't urgent. It is the cheapest pattern; many
providers offer a batch API at a lower price, with results hours later.

**Long-running workflow with people in it.** A process that spans hours or days, with steps waiting
for people: a rollback that needs an engineer, a refund that needs a manager.

```mermaid
sequenceDiagram
    participant Agent
    participant Store as Saved state
    participant Human
    Agent->>Agent: work until a step needs a decision
    Agent->>Store: save the state and the pending request
    Agent->>Human: notify (Slack, email, admin screen)
    Note over Agent: the process can stop or restart
    Human->>Store: approve or deny
    Store->>Agent: resume from the saved state
    Agent->>Agent: continue to the end
```

The harness in [controlling what an agent may do](agent-control.md) blocks on `input()`, which is
exactly what this pattern can't do. It needs the run's state saved outside the process, and a way
to resume it from another one.

**Agent as a service.** Your agent, or its tools, made available to other agents: an IDE
assistant, a colleague's agent, an internal platform. The protocols are MCP for tools and A2A for
whole agents ([several agents](multi-agent.md)). A tool exposed to other agents is exposed to
whoever controls them, so the permission checks belong at that boundary.

**Channels.** Separately from the pattern, results reach people through a **channel**: a chat
widget, a CLI, a voice line, email, Slack or Teams, a notification, or simply updated data in your
app (a ticket that is now tagged). The asynchronous patterns need an explicit delivery step:
decide where the result goes and how people find out.

## The decoupled worker pattern

Agents that run independently of users, picking up work from a queue, follow the same rules as any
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

The agent call itself is one line. The engineering is everything around it:

| Rule | Why | How |
|---|---|---|
| **Claim with a lease** | a worker can crash mid-job | the job reappears after a timeout: a queue's visibility timeout, or `SELECT … FOR UPDATE SKIP LOCKED` with an expiry column in Postgres |
| **Make actions idempotent** | a job can run twice | use the job id as a deduplication key for side effects. More important for agents than for normal code: the model may decide differently the second time |
| **Retry, then dead-letter** | rate limits and timeouts are normal; some jobs never succeed | retry transient errors with backoff; after N failures move the job aside for a person to inspect |
| **Checkpoint long runs** | redoing 10 finished steps after a crash wastes money and may repeat actions | durable execution: the framework's checkpoints, or an engine such as Temporal or DBOS |
| **Limit concurrency** | provider rate limits and budgets | a concurrency limit per agent, or a fixed number of workers |
| **Track status** | users and operators need to know where a job is | queued → running → waiting for approval → done or failed |
| **Deliver the result** | nobody is waiting on screen | webhook, email, Slack, status page, or update the record that triggered the job |
| **Cap each run** | an agent can loop | a step and token budget and a timeout per run ([the agent loop](agent-harness.md)); record the cost of each job |

**Why this pattern suits slow models.** A 70-second answer is unusable in chat and irrelevant in a
background job. Small local models, like `qwen3:1.7b` on a laptop CPU in this book, are far more
practical behind a queue than in front of a user. The same goes for expensive steps such as
reasoning, long tool chains and evals: move them out of the user's way.

## Combining models: the cascade

[Several agents](multi-agent.md) covers how agents divide a task. One more combination is about
models rather than agents: a **cascade** sends every request to a small, cheap model first, and
only the hard or uncertain ones to a larger one.

```mermaid
flowchart LR
    I[Request] --> S[Small model, e.g. local qwen3:1.7b]
    S --> C{Confident and passes checks?}
    C -->|yes, most traffic| OUT[Answer]
    C -->|no| L[Large hosted model] --> OUT
```

Most traffic is easy. A cascade lets a small, private, cheap model handle it, and pays for an
expensive model only where it matters. "Confident" should be decided in code where possible: the
answer check passed, retrieval scores are high, the router didn't choose "escalate". Measure the
split and the quality of both paths with evals ([Evaluating agents](evaluation/02-error-analysis.md)).

## Scaling: the model is the limit

An agent library runs inside your process; scaling it is ordinary service scaling. A run spends
most of its time waiting for the model, so one async process can keep many runs in flight, and any
replica can continue any conversation if the state is stored outside the process. The real limits
are elsewhere:

| Bottleneck | Why | What helps |
|---|---|---|
| **Provider rate limits** | agents make several model calls per answer and resend the scratchpad each time | context management ([the agent loop](agent-harness.md)), prompt caching, a smaller model for simple steps, batch for offline work |
| **Latency** | each tool round trip is another full model call | fewer steps, reasoning only where needed, streaming |
| **Self-hosted inference** | Ollama on a laptop CPU handles one request at a time | an inference server built for concurrency on a GPU (vLLM, SGLang) |
| **Slow tools** | blocking calls stall the process | async tools, timeouts on every tool |
| **Cost** | requests × steps × context size | budgets per run, and evals to find the smallest model that's good enough |

A back-of-the-envelope example, with illustrative numbers: an agent averaging 4 model calls per
answer, with 3,000 input tokens each, uses 12,000 input tokens per user message. A provider limit
of 400,000 input tokens per minute then allows about 33 user messages per minute, however many
servers you run.

Where the agent's state lives changes the picture: an agent that keeps nothing between calls
scales like a web service, and one that keeps state per key scales like the stream it runs in.
That is the next chapter, [stateless and stateful agents](architecture.md).

## Choosing a pattern

| Situation | Start with |
|---|---|
| The user needs the answer to continue | chat, or embedded |
| The task is well defined | embedded, not chat |
| It takes more than about 10 seconds, or needs approval | queue and workers, with notifications |
| Input comes from systems, not people | event-driven, behind a queue |
| High volume, nobody waiting | batch |
| Runs last minutes to days and must survive restarts | a long-running workflow, with durable execution |
| Other agents or tools need your capabilities | agent as a service, over MCP or A2A |
| Most requests are easy, a few are hard | a cascade |

How each framework supports these: PydanticAI in
[deploying PydanticAI agents](../pydantic-ai/docs/architecture-patterns.md), LangGraph and Flink
Agents in [stateless and stateful agents](architecture.md), and all three side by side in
[what each framework provides](frameworks.md).
