# Agent architectures: stateless, stateful, and what frameworks really give you

The two tracks in this repository build agents in two very different ways. A
[PydanticAI](../pydantic-ai/README.md) agent is a function you call from your service: it keeps
nothing between calls. A [Flink Agents](../flink-agents/README.md) agent lives inside a streaming
job and keeps its memory next to the code that uses it, split by key across a cluster.

This page explains why that difference matters, what each kind of framework actually gives you,
and which patterns combine them. For how an agent is triggered, how its results reach people,
and how it scales, see [where an agent sits in a system](deployment-patterns.md).

1. [Stateless and stateful agents](#1-stateless-and-stateful-agents)
2. [Why Flink keeps state locally, and why RocksDB](#2-why-flink-keeps-state-locally-and-why-rocksdb)
3. [Four ways frameworks handle state](#3-four-ways-frameworks-handle-state)
4. [What each framework really offers](#4-what-each-framework-really-offers)
5. [Scalability: what actually limits you](#5-scalability-what-actually-limits-you)
6. [Typical patterns](#6-typical-patterns)
7. [Choosing](#7-choosing)

---

## 1. Stateless and stateful agents

An agent always has state: the conversation so far, facts about the user or device, a count of
recent errors. The question is **where that state lives between two runs**.

**Stateless agent (state outside).** The process keeps nothing between runs. Each run loads its
state from a database, runs the model, and writes the state back. This is what the PydanticAI
lessons do: you pass `message_history` in and store `result.all_messages()` afterwards.

**Stateful agent (state with the compute).** The runtime partitions input by key (user, device,
log source) and always sends a key's events to the same worker. That worker keeps the key's state
locally and the runtime snapshots it for recovery. This is Flink's keyed state, and it is what
`ctx.short_term_memory` is in the [log-triage example](../flink-agents/README.md).

```mermaid
flowchart LR
    subgraph Stateless["Stateless: any worker, state in a database"]
        E1[event for key A] --> W1[worker 1]
        E2[event for key A] --> W2[worker 2]
        W1 <-->|read + write| DB[(Database)]
        W2 <-->|read + write| DB
    end
    subgraph Stateful["Stateful: one owner per key, state local"]
        F1[event for key A] --> P{partition by key}
        F2[event for key A] --> P
        P --> T1[worker owning A<br/>local state for A]
        T1 -.->|periodic snapshot| S[(Checkpoint storage<br/>e.g. S3)]
    end
```

### What changes

| | Stateless | Stateful (keyed) |
|---|---|---|
| **Scaling** | add replicas; any replica serves any request | add parallelism; keys are redistributed between workers |
| **Reading state** | a network round trip to a database on every run | a local read (memory or local disk) |
| **Two events for the same key at once** | both workers read the same old state; one write is lost unless you lock or use optimistic versioning | impossible: one worker owns the key and processes its events in order |
| **Crash in the middle** | the database write and "message done" (queue ack, Kafka offset) are separate steps, so after a crash the update is lost or applied twice | state and input position are checkpointed **together**; after recovery both go back to the same consistent point |
| **Operating it** | a web service and a database: familiar | a Flink cluster, checkpoints, savepoints, state schema upgrades |
| **Natural fit** | people waiting for an answer: chat, embedded features, APIs | event streams: logs, transactions, sensors, clickstreams |

### The honest part: it's not about latency

The model call takes seconds. A database read takes a few milliseconds, so saving it does not make
an agent faster. Local state matters for three other reasons:

1. **Correctness per key.** Ordering and a single writer per key come with the runtime. In a
   stateless design you build them yourself: per-key locks, optimistic versions, a key-partitioned
   queue. LangGraph's deployment server, for example, needs explicit "double texting" strategies
   for a second message that arrives while a thread is still running.
2. **State consistent with the input.** "The agent saw event N, and its memory reflects exactly
   events 1..N" survives a crash. With a queue plus a database this needs an outbox or
   transactional tricks, and it's easy to get wrong.
3. **Work before the model.** Most events should never reach an LLM. Counting errors per source
   over 5 minutes, removing duplicates, joining with reference data, only calling the model when
   something unusual happens: these are stateful stream operations. In Flink they run in the same
   job, on the same keyed state, as the agent.

If your events arrive one at a time from people, a stateless service with a database is simpler
and good enough. Stateful pays off when events are many, arrive from machines, and need memory
per key.

---

## 2. Why Flink keeps state locally, and why RocksDB

Flink stores keyed state in a **state backend**:

| Backend | Where state lives | Good for |
|---|---|---|
| Heap (`HashMapStateBackend`) | Java objects in TaskManager memory | small state, fastest access |
| RocksDB (`EmbeddedRocksDBStateBackend`) | an embedded RocksDB database on each TaskManager's local disk, with an in-memory cache | state larger than memory; incremental checkpoints |
| ForSt (Flink 2.x, "disaggregated state") | a RocksDB-derived store that keeps state primarily on remote storage (e.g. S3), with local disk as a cache | very large state, fast recovery and rescaling |

**Why agents push you towards RocksDB.** Agent memory is large compared with typical streaming
state. A rough example (illustrative numbers): 1 million log sources, each keeping its last 20
messages at about 1 KB each, is about 20 GB of state. That doesn't fit comfortably on the Java
heap, but it's easy for RocksDB on local SSDs.

**What RocksDB gives you:**

- **State larger than memory.** RocksDB is an LSM-tree key-value store: recent data in memory,
  everything else in sorted files on disk.
- **Incremental checkpoints.** A checkpoint uploads only the files that changed since the previous
  one, so taking a checkpoint stays cheap as state grows.
- **Recovery and rescaling.** State is split into key groups. After a failure, or when you change
  parallelism, each worker restores only the key groups it now owns.
- **The cost:** every access serialises and deserialises, so it is slower than heap state. For
  agents this hardly matters next to a model call that takes seconds.

**ForSt** (Flink 2.0+) goes one step further: remote storage becomes the main copy, so a restarted
or rescaled worker doesn't have to download its state before it can start.

**State is not forever.** Agent memory needs limits: keep the last N messages, summarise
([lesson 13](../pydantic-ai/docs/13-short-term-memory.md) shows the trade-off), and set a TTL so
idle keys expire. Flink Agents supports TTL on short-term memory since 0.3. TTL also helps with
privacy: personal data in state is also in every checkpoint.

### State recovery is not side-effect recovery

Flink restores **its own** state exactly once. Model calls and tool calls go to the outside world
and may run again after a recovery. Flink Agents addresses part of this: an **action state store**
(Kafka, or Fluss since 0.3) records completed actions, so they aren't executed again when the job
recovers. A tool that sends an email or opens a ticket must still be idempotent. Use the event id
as a deduplication key, exactly as in the
[worker pattern](deployment-patterns.md#the-decoupled-worker-pattern).

**Fluss is a backend for the action state store, not memory.** [Apache Fluss](https://fluss.apache.org/)
is streaming table storage built for Flink. Set as the action state store
(`actionStateStoreBackend: fluss`), it keeps the recorded results of `durable_execute` calls in
a Fluss table (`flussActionStateDatabase`, `flussActionStateTable`, with
`flussActionStateTableBuckets` buckets) instead of a Kafka topic. Same role, same guarantee: it
only helps when the job resumes from a completed checkpoint. The agent never reads it as memory.
This book ran the Kafka backend ([lesson 9](../flink-agents/docs/09-durable-execution.md)); Fluss
wasn't run here. [Lesson 7](../flink-agents/docs/07-memory.md#where-each-kind-of-state-lives) lists
where each kind of state lives, and whether a checkpoint covers it.

---

## 3. Four ways frameworks handle state

Comparisons of agent frameworks usually focus on APIs. The more useful question is: **where does
state live, and who keeps it consistent with what has happened?**

| Approach | Example | Where state lives | Who keeps it consistent | After a crash |
|---|---|---|---|---|
| **Library, you own the state** | PydanticAI, plain SDK calls | your database | you | the run is lost; the client or the queue retries it |
| **Checkpointed graph** | LangGraph | a checkpointer (Postgres, …) saves state after every step of a thread | the framework, per thread | resume from the last saved step, once something restarts it |
| **Durable execution** | Temporal, DBOS, Prefect, Hatchet (with PydanticAI or LangGraph) | the engine's event history: the result of each step | the engine, per workflow | restarted automatically; finished steps are replayed from history, not run again |
| **Stream-native, keyed** | Flink Agents | keyed state in the stream job (heap, RocksDB, ForSt) | Flink checkpoints, together with input offsets | the whole job rolls back to the last checkpoint and replays input from there |

Two things to notice:

- **Durable execution and Flink are both stateful per key** (per workflow id; per record key).
  The difference is scale and shape. A Temporal workflow is a long, mostly waiting process: days,
  with approvals. A Flink key receives a continuous stream of events: millions of keys, each event
  handled in seconds.
- **"Memory" means different things.** A mapping:

| Memory | PydanticAI | LangGraph | Flink Agents (0.4) |
|---|---|---|---|
| Within one run | the run's messages | graph state of the run | sensory memory |
| Across runs, same conversation or key | `message_history` you store and reload | thread checkpoints (`thread_id`) | short-term memory: keyed state, with TTL |
| Across conversations, long-term facts | your own store ([lesson 14](../pydantic-ai/docs/14-long-term-memory.md)) | the `Store` interface | long-term memory: Mem0 writing to an external vector store, per job, key and memory set, one model call per write ([lesson 7](../flink-agents/docs/07-memory.md#long-term-memory)) |

---

## 4. What each framework really offers

PydanticAI, LangGraph and Flink Agents are often compared, but they don't sit at the same level.
The first two are libraries that run inside your service. Flink Agents runs agents inside a
distributed stream-processing engine. "How does it scale" means something different for each.

The details below reflect the state of each project in December 2026.

Each row is shown working in a lesson: [What each framework provides](frameworks.md) links the
same concept to its lesson in all three projects, and lists what the runs showed.

| | PydanticAI | LangGraph | Flink Agents |
|---|---|---|---|
| **What it is** | Python library: one agent loop, typed in and out | Python library: agents as graphs of steps (nodes) with shared state | Apache Flink sub-project: agents as operators in a streaming job (Python and Java) |
| **State model** | stateless; you store state | stateful per thread, in a checkpointer | stateful per key, in Flink state |
| **Where a run lives** | in your process | in your process; one run lives in one process | spread across a Flink cluster, partitioned by key |
| **Scales by** | more stateless replicas or workers | the same: stateless executors, a shared checkpoint store, a queue | Flink parallelism: more task slots and partitions |
| **State and recovery** | you store the history; crash recovery via durable execution (Temporal, DBOS, Prefect, Hatchet) | built in: a checkpointer saves state after every step (e.g. Postgres, DynamoDB); resume from the last saved step | Flink's own state and checkpointing, plus an action state store so completed actions don't run again |
| **Best at** | embedded agents, typed output, chat, workers | long, branching workflows with pauses that must resume | high-volume event streams (Kafka and the like) |
| **You still build** | queues, persistence, per-session concurrency control | the deployment (or use the managed Agent Server), the queue, idempotent tools | idempotent tools, prompt and model versioning, the operation of a Flink cluster |
| **Maturity** | stable, 2.x | stable, 1.3.x | pre-1.0 (0.4, October 2026); APIs documented as experimental and subject to incompatible changes |

### PydanticAI and LangGraph: same scaling model, different defaults

Both are libraries, so a single run executes in one process, and both scale out the same way:
stateless executors, state in a database, a queue for long work. Neither has a throughput
advantage: both are limited by the model ([scalability](#5-scalability-what-actually-limits-you)).

The difference is where durable state comes from:

- **LangGraph has persistence built in.** A checkpointer (Postgres in production; the in-memory
  default doesn't survive a restart) saves the graph's state after each node. Pausing for
  approval, resuming the next day, and replaying from a step come with the framework. A managed
  Agent Server is available if you'd rather not operate it yourself.
- **PydanticAI keeps the core small** and gets durability from dedicated engines (Temporal, DBOS,
  Prefect, Hatchet). Their guarantees are stronger than saving checkpoints, at the cost of one
  more system to run.
- **Checkpoints are not crash recovery.** If the process dies mid-run, a checkpointed run stops
  until something restarts it from the last checkpoint. Durable execution engines do that
  restart automatically, which is why Temporal integrations exist for both frameworks.

For graph-shaped workflows, PydanticAI has its own `pydantic_graph` package; this repository
doesn't use it.

### Flink Agents: a different category

Flink Agents targets event-driven processing at a scale the libraries don't aim for: large event
streams, where each event is enriched, classified or acted on by an agent, and Flink handles
partitioning, ordering per key, backpressure and recovery.

- **The model is still the bottleneck, and here it bites first.** At thousands of events per
  second, an LLM call per event hits rate limits and cost immediately. Filter, aggregate or batch
  events before the agent, and consider small or self-hosted models.
- **Replays cost money.** Recovering from a checkpoint, or reprocessing a Kafka topic with a new
  prompt, sends the replayed events to the model again. The answers may differ from the first time.
- **Not a fit for chat or embedded features,** and still pre-1.0. A natural choice for teams
  that already run Flink.

---

## 5. Scalability: what actually limits you

Every framework above can add workers. None of them can add model capacity, so the first limit is
almost always the model provider, not the framework.

| Limit | Stateless libraries | Flink Agents |
|---|---|---|
| **Model rate limits and cost** | requests × steps × context size; spikes go to a queue | the same, multiplied by event volume; a slow model creates backpressure that propagates up to Kafka |
| **State access** | one database shared by all replicas; hot keys and connection limits | local per worker; limited by disk and checkpoint size |
| **Concurrency per key** | your problem (locks, versions) | handled: one owner per key |
| **Adding capacity** | add replicas in seconds | rescale from a savepoint; keyed state is redistributed |
| **Hot keys** | one busy user stresses the database | one busy key stays on one worker, which can't be split further |
| **Recovery cost** | retry the failed requests | the whole job (or region) goes back to a checkpoint and replays input |

A back-of-the-envelope example (illustrative numbers): 2,000 log events per second, with one model
call each at 1,500 input tokens, is 180 million input tokens per minute. No provider quota or
budget absorbs that. If a stateful pre-filter sends only 1 event in 500 to the model, the agent
needs 360,000 tokens per minute. **In streaming agents, the architecture's main job is deciding
which events deserve a model call.**

---

## 6. Typical patterns

Most real systems combine more than one of these.

**A. Request and response (stateless).** An API replica runs the agent while someone waits; the
history is stored in a database. Chat, "summarise this", form filling.
*Framework:* PydanticAI, LangGraph. ([lessons 1–8](../pydantic-ai/README.md))

**B. Queue and workers (stateless).** Jobs go into a queue and workers claim them. Email triage,
document processing. *Framework:* PydanticAI or LangGraph workers, plus durable execution for long
jobs. ([details](deployment-patterns.md#the-decoupled-worker-pattern))

**C. Long-running workflow (stateful per workflow).** Runs that pause for approvals or wait for
days. *Framework:* LangGraph with a checkpointer, or Temporal or DBOS with either library.

**D. Agent in the stream (stateful per key).** Every event of a stream goes to an agent that has
memory per key. Log triage per source (this repository's Flink example), fraud review per account,
alerts per device. *Framework:* Flink Agents.

**E. The stream filters, the agents work.** Flink does the cheap stateful work (windows, counts,
deduplication, joins) and publishes only interesting events to a topic, where stateless agent
workers handle them. This uses Flink where it's strong and keeps the agents simple.

```mermaid
flowchart LR
    K[(Kafka: raw events)] --> F[Flink: key, window, filter<br/>state in RocksDB]
    F -->|1 in 500 events| T[(Kafka: incidents)]
    T --> W[PydanticAI workers]
    W --> O[(Tickets / alerts)]
```

**F. The stream maintains context; the chat agent reads it.** Flink keeps an up-to-date view per
entity (a customer's recent orders, a service's recent incidents) in a database or key-value
store. A chat agent reads it through a tool. The stateful part is fast and always current; the
agent stays stateless. This is CQRS applied to agents.

**G. Cascade across paradigms.** A small model in the stream labels events; uncertain cases go to
a queue where a larger model, or a person, decides.
([Cascade](deployment-patterns.md#combining-models-the-cascade))

---

## 7. Choosing

| Situation | Choice |
|---|---|
| A person is waiting for the answer | stateless library (PydanticAI or LangGraph) behind an API |
| Typed agents inside services and workers | PydanticAI, adding durable execution when runs get long |
| The workflow itself is the hard part (many branches, loops, pauses and resumes) and you want state handling built in | LangGraph (or `pydantic_graph`), or durable execution |
| Machine-generated events, many per second, with memory needed per key | Flink, with the agent in the stream (D) or after it (E) |
| You don't run Flink yet and volume is moderate | a key-partitioned queue (e.g. Kafka partitions) with stateless workers; move to Flink when windows, joins or state size make that painful |
| Agents applied to every event of a high-volume stream, and you already run Flink | Flink Agents, planning for an early-stage API |

Next: [Running agents in production](production-concerns.md) covers what none of these
frameworks solves for you.

### Sources

- Apache Flink Agents release announcements: [0.1.0](https://flink.apache.org/2025/10/15/apache-flink-agents-0.1.0-release-announcement/),
  [0.2.0](https://flink.apache.org/2026/02/06/apache-flink-agents-0.2.0-release-announcement/)
  (memory types, action state store),
  [0.3.0](https://flink.apache.org/2026/06/19/apache-flink-agents-0.3.0-release-announcement/)
  (Mem0 long-term memory, Fluss action state store, short-term memory TTL),
  [0.3.1](https://flink.apache.org/2026/07/25/apache-flink-agents-0.3.1-release-announcement/),
  [0.4.0 and later](https://flink.apache.org/posts/)
- [Disaggregated State Management in Apache Flink 2.0](https://www.vldb.org/pvldb/vol18/p4846-mei.pdf) (VLDB 2025) and
  [FLIP-427: ForSt, Disaggregated State Store](https://cwiki.apache.org/confluence/display/FLINK/FLIP-427%3A+ForSt+-+Disaggregated+state+Store)
- [LangGraph durable execution documentation](https://docs.langchain.com/oss/python/langgraph/durable-execution)
- [Building LangGraph: designing an agent runtime](https://blog.langchain.com/building-langgraph) (LangChain)
- [Temporal's LangGraph plugin adds durable execution](https://temporal.io/blog/temporal-langgraph-plugin-durable-execution) (Temporal, a vendor of durable execution)
- [Build durable AI agents with LangGraph and Amazon DynamoDB](https://aws.amazon.com/blogs/database/build-durable-ai-agents-with-langgraph-and-amazon-dynamodb/) (AWS)
- [LangGraph 1.2 deep dive](https://dev.to/x4nent/langgraph-12-deep-dive-per-node-timeouts-error-handlers-graceful-shutdown-deltachannel--2mp2) (community article)
