---
title: "How Flink runs a job"
description: "The Flink you need for these lessons: the dataflow graph, JobManager and TaskManagers, keys, state, checkpoints, savepoints, and the Kubernetes Operator."
order: 0
---

# How Flink runs a job

Flink Agents is a library on top of Apache Flink, and the lessons use Flink's words without
stopping to explain them: TaskManager, slot, `keyBy`, checkpoint, savepoint. This page explains
them, using only what the lessons and the [log-triage apps](../README.md) need. You can skip it
if you already know Flink.

## The job: a graph of operators

A Flink program doesn't process data when it runs. It builds a **dataflow graph**: sources, then
operators that transform records, then sinks. It then submits the graph to a cluster, which runs
the graph until the input ends or, for a stream, indefinitely. Every lesson builds the same small
graph (`flink_lessons/common.py`):

```python
outputs = agents_env.from_datastream(stream, key_selector=lambda r: r[key]).apply(agent).to_datastream()
```

That line is **source → keyBy → agent → sink**. The agent is one operator in the graph, and the
rest of the job is ordinary Flink ([lesson 10](10-datastream-and-windows.md) adds a filter before
it and a window after it).

Each operator runs as **parallel subtasks**. With parallelism 4, four copies of the agent operator
run at once, each handling part of the stream.

## The cluster: one JobManager, several TaskManagers

- The **JobManager** coordinates the job. It schedules subtasks, triggers checkpoints, and decides
  what to restart after a failure. It doesn't process records.
- The **TaskManagers** are the workers: JVM processes that run the subtasks. Each one offers a
  fixed number of **task slots**, and each slot runs one parallel slice of the job. A job with
  parallelism 4 needs 4 slots, on one TaskManager or spread across several.

Your Python actions run in Python **inside the TaskManager**. Flink Agents runs them through
Pemja, which embeds a Python interpreter in the TaskManager's JVM. When this layer breaks, it
shows: [lesson 9](09-durable-execution.md)'s `No module named 'pemja'` is the embedded
interpreter failing to start. Model and tool calls don't run in Flink: they leave the
TaskManager as requests to Ollama, an MCP server or any other external service.

```mermaid
flowchart LR
  kafka[("Kafka topic<br/>log-records")]
  subgraph flink["Flink cluster: checkpointed with the job"]
    direction TB
    jm["JobManager<br/>schedules, triggers checkpoints"]
    subgraph tm["TaskManager slot"]
      direction TB
      agent["agent operator<br/>Python actions via Pemja"]
      state[("keyed state<br/>short-term memory")]
      agent --- state
    end
    jm -.-> tm
  end
  subgraph outside["Outside the job: not rolled back"]
    direction TB
    ollama["Ollama<br/>chat model, embeddings"]
    ass[("action state store<br/>Kafka topic or Fluss table")]
    mem0[("Mem0's vector store<br/>long-term memory")]
    ckpt[("checkpoint storage<br/>volume or object store")]
  end
  out[("Kafka topic<br/>triage-results")]
  kafka --> agent --> out
  agent <--> ollama
  agent -.-> ass
  agent -.-> mem0
  state -. checkpoint .-> ckpt
```

Everything inside the cluster box is checkpointed with the job. Everything outside it is a
separate system with its own durability, and a rollback of the job doesn't undo what was written
there. Checkpoint storage is where the snapshots go; the action state store records completed
model and tool calls ([lesson 9](09-durable-execution.md)); Mem0's vector store holds long-term
memory ([lesson 7](07-memory.md), which also tabulates [where each kind of state lives](07-memory.md#where-each-kind-of-state-lives)).

## Keys: why runs for one key never overlap

`keyBy` (in Flink Agents, the `key_selector` of `from_datastream`) sends every record with the
same key to the **same subtask**. Flink hashes each key into one of a fixed number of **key
groups** (the job's maximum parallelism, 128 by default), and each subtask owns a range of key
groups. A subtask handles its records one key at a time, in order. That gives
[lesson 1](01-workflow-agent.md) its guarantee: runs for one key never overlap, and each key has
its own state without locks.

The same mechanism makes rescaling possible. When parallelism changes, key groups move between
subtasks as whole units, and their state moves with them.

## State and checkpoints

**Keyed state** is a value Flink keeps per key inside the operator; short-term memory
([lesson 7](07-memory.md)) is keyed state. It lives in a **state backend**: on the Java heap, or in
RocksDB on the TaskManager's local disk. [Section 2 of the architecture chapter](../../docs/architecture.md#2-why-flink-keeps-state-locally-and-why-rocksdb)
compares the backends.

A **checkpoint** is a consistent snapshot of the whole job: every operator's state, plus each
source's position in its input. The JobManager starts one by injecting a **checkpoint barrier**
into each source. Barriers flow through the graph with the records. When an operator has received
the barrier on all its inputs, it writes its state and passes the barrier on. When every operator
has done so, the checkpoint is complete and is kept in durable storage (a volume, S3, HDFS).

After a failure, Flink restarts the job from the last completed checkpoint: state goes back to
that moment, and the sources rewind to the positions saved with it. Records after the checkpoint
are processed again. That is exactly-once for Flink's own state, but not for calls to the outside
world, which is what [lesson 9](09-durable-execution.md)'s action state store is for.

A **savepoint** is a checkpoint you take on purpose, in a portable format, to stop a job and start
a new version of it (new code, new parallelism) from the same state. Upgrades use it so that
short-term memory survives a redeploy.

## Where the job runs

- **MiniCluster.** Every lesson runs on a MiniCluster: a JobManager and a TaskManager inside one
  local JVM, started when the program calls `execute`. Nothing to install apart from Java.
- **A real cluster** has separate JobManager and TaskManager processes, usually in containers.
  In **application mode** each job gets its own cluster, which starts with the job and stops with
  it. In **session mode**, one long-running cluster accepts many jobs, which share its
  TaskManagers.
- **Kubernetes.** The [Flink Kubernetes Operator](https://nightlies.apache.org/flink/flink-kubernetes-operator-docs-stable/)
  adds a `FlinkDeployment` resource: you describe the job, and the operator creates the
  JobManager and TaskManager pods, takes savepoints, and performs upgrades.

The log-triage apps' [`flink-python-api.yaml`](../deploy/k8s/manifests/flink-python-api.yaml) is a
`FlinkDeployment` in application mode. It shows every idea on this page:

| Setting | What it does |
|---|---|
| `taskmanager.numberOfTaskSlots: "1"`, `parallelism: 1` | one TaskManager with one slot runs the whole job |
| `state.backend.type: rocksdb` | keyed state (short-term memory) in RocksDB on the TaskManager |
| `execution.checkpointing.interval: 30s`, `incremental: "true"` | a checkpoint every 30 s, uploading only what changed |
| `execution.checkpointing.dir`, `savepoint-dir` | checkpoints and savepoints on the `flink-data` volume |
| `upgradeMode: savepoint` | an upgrade stops the job with a savepoint and starts the new version from it |
| `OLLAMA_BASE_URL` in the pod's environment | where model calls go: a service outside Flink |
| `ACTION_STATE_KAFKA_BOOTSTRAP`, `ACTION_STATE_TOPIC` | the Kafka topic where durable execution records completed calls |
| `job-identifier`: not set | log-triage doesn't use long-term memory. An app that does must set it ([lesson 7](07-memory.md#long-term-memory)) |
| `entryClass: ...PythonDriver`, `-pym log_triage.api_app.main` | the JobManager runs the Python program that builds the graph |

The [Kubernetes section of the README](../README.md#run-on-kubernetes-flink-kubernetes-operator-strimzi-kafka-kind)
has the commands, and what was verified on a kind cluster.

**Next:** [Lesson 1: A Workflow Agent](01-workflow-agent.md)
