# Flink Agents: log incident triage

> Part of the [agentic tutorial](../README.md): the first stage of its [pipeline](../docs/pipeline.md).
> The [production guides](../docs/production-concerns.md) quote this project's code: every excerpt
> there is copied from the files here and checked by the tests.

Apache Flink Agents **0.4.0** on Flink **2.3.0**, in two parts, both running against a local Ollama
model (`qwen3:1.7b`):

- **[14 lessons](docs/index.md)**, one Flink Agents component each, every one a real Flink job:
  actions and events, chat models and prompts, structured output and `await ctx.chat`, tools,
  the prebuilt ReAct agent, CEL trigger conditions, memory, retrieval, durable execution with a
  crash and replay, the agent inside a DataStream job, MCP, observability, testing with a
  scripted model, and YAML vs Python vs Java. Each guide shows real output, what went wrong, and
  how PydanticAI and LangGraph do the same.
- **The log-triage apps** (below), the capstone: a stream of log records, keyed by their
  `source`, goes through an agent that decides for each one whether it needs a person's attention
  (`alert`) or not (`noise`), with memory per source, a known-issue lookup tool and incidents for
  unexplained alerts. Its incidents are the input of the [LangGraph workflow](../langgraph/README.md).

```bash
cd python
uv run python -m flink_lessons.l01_workflow_agent      # lessons: python -m flink_lessons.<file>
```

| Example | Definition | Entry point |
|---|---|---|
| YAML API | [yaml_app/agent.yaml](python/src/log_triage/yaml_app/agent.yaml) | `python -m log_triage.yaml_app.main` |
| Direct Python API | [api_app/agent.py](python/src/log_triage/api_app/agent.py) | `python -m log_triage.api_app.main` |
| Windowed (aggregate before the agent) | [windowed_app/main.py](python/src/log_triage/windowed_app/main.py) | `python -m log_triage.windowed_app.main` |
| Direct Java API | [LogTriageAgent.java](java/src/main/java/org/example/logtriage/LogTriageAgent.java) | `org.example.logtriage.Main` |

The YAML and Python-API agents share the same actions ([actions.py](python/src/log_triage/actions.py))
and logic ([triage_logic.py](python/src/log_triage/triage_logic.py)). The Java agent is a port of
both ([TriageLogic.java](java/src/main/java/org/example/logtriage/TriageLogic.java)); the tests
check that the prompt and the known-issue catalogue are identical in both languages.

## The agent

```text
LogRecord(source, message, ts, id), keyed by source
  input ──> triage_log ──┬── critical record or token budget spent ──> rule-based result
                         └── ChatRequestEvent ──> built-in chat/tool loop (lookup_known_issue)
  chat_response ──> emit_triage_result ──> validate, apply rules, update memory,
                                           open incident (durable) ──> OutputEvent
  any failure about the record ──> dead_letter output (never an exception)
```

| Concern | Where | Guide |
|---|---|---|
| Every output stamped with agent version, prompt version, model, tokens | `result_record` | [page 1](../docs/production/01-change-and-replay.md) |
| Versioned, bounded per-source memory of derived facts; 7-day TTL | `load_history`, `remember`, `config.configure` | [page 1](../docs/production/01-change-and-replay.md) |
| Instructions and data apart; output schema; rules the model can't override; injection markers | `build_user_message`, `Verdict`, `final_label` | [page 2](../docs/production/02-untrusted-input.md) |
| Dead-letter outputs, retries, durable incident creation with idempotency keys | `actions.py`, `backends.py` | [page 3](../docs/production/03-failures-and-backpressure.md) |
| Event time in the prompt and memory; windowed aggregation | `summarise_history`, `windowing.py` | [page 4](../docs/production/04-time.md) |
| Metrics, per-source token budget | `_count`, `within_budget`, `spend` | [page 5](../docs/production/05-observability-and-cost.md) |
| Evals with `pydantic_evals` against the real model | [evals.py](python/src/log_triage/evals.py) | [page 6](../docs/production/06-evals.md) |

## Run locally (MiniCluster)

Needs Ollama with the model (`ollama pull qwen3:1.7b`) and JDK 17.

Python: uv and **a system or pyenv Python 3.11** (`flink-agents` 0.4.0 requires Python < 3.13).
The project refuses uv's own Python builds (`python-preference = "only-system"`): with them, the
Flink JVM that embeds Python (Pemja) dies silently when the job starts, on macOS at least.

```bash
cd python
uv venv --python "$(pyenv root)/versions/3.11.10/bin/python"   # or any system 3.11 / 3.12
uv sync
export JAVA_HOME=$HOME/.sdkman/candidates/java/17.0.7-tem
uv run pytest -q                                                  # logic, actions, wiring, evals harness, lessons (2 MiniCluster jobs)
uv run python -m log_triage.api_app.main --input sample_records.jsonl
uv run python -m log_triage.yaml_app.main --input sample_records.jsonl
uv run python -m log_triage.windowed_app.main --input sample_burst.jsonl
uv run python -m log_triage.evals --repeat 2                       # scores against the real model
```

Each run prints one JSON output per record; incidents go to `out/incidents.jsonl`. On a laptop
CPU, the six sample records take about a minute.

Java (JDK 17, Maven):

```bash
cd java
export JAVA_HOME=$HOME/.sdkman/candidates/java/17.0.7-tem
mvn clean compile exec:exec -Dexec.args="--input ../python/sample_records.jsonl"
```

Settings come from environment variables, with defaults for a local Ollama: `OLLAMA_BASE_URL`,
`OLLAMA_MODEL` (default `qwen3:1.7b`), `OLLAMA_REQUEST_TIMEOUT`, `OLLAMA_THINK` (default
`false`), `LOG_TRIAGE_INCIDENTS`, and `ACTION_STATE_KAFKA_BOOTSTRAP` + `ACTION_STATE_TOPIC` to
enable the Kafka action state store.

`stream_env()` in [runtime.py](python/src/log_triage/runtime.py) exports `PYTHONPATH`
(site-packages + `src`) before the Flink JVM starts: the Python embedded in the JVM finds packages
only through it.

## Run on Kubernetes (Flink Kubernetes Operator, Strimzi Kafka, kind)

Needs kind >= v0.33.0 (Strimzi 1.3 requires Kubernetes >= 1.32; the cluster uses 1.34.11).

```bash
deploy/k8s/up.sh                      # cluster, operators, Kafka + topics, Ollama + model, images
deploy/k8s/deploy.sh python-api       # or yaml / java-api; one at a time on a small node
deploy/k8s/produce.sh < python/sample_records.jsonl
deploy/k8s/produce.sh --consume                       # triage-results
deploy/k8s/produce.sh --consume triage-dead-letter    # failed runs
kubectl -n log-triage delete flinkdeployment --all
deploy/k8s/down.sh
```

- Records flow `log-records` → agent → `triage-results`, and failed runs → `triage-dead-letter`.
  `produce.sh` keys each record by `source`, so a source's records stay in order.
- State: RocksDB with incremental checkpoints every 30 s, and savepoints, on the `flink-data`
  volume ([flink-storage.yaml](deploy/k8s/manifests/flink-storage.yaml)). `upgradeMode: savepoint`
  keeps short-term memory across upgrades. A real cluster uses object storage instead.
- Durable execution uses a Kafka action state store (one topic per app).
- [python.Dockerfile](deploy/k8s/docker/python.Dockerfile): `flink:2.3.0-java17` + `flink-python`
  and the Kafka connector in `lib/` + Python 3.11 and the `uv.lock` dependencies in `/opt/venv`.
  It uses uv's managed Python build (the base image has no 3.11), which works with Pemja on Linux.
- [java.Dockerfile](deploy/k8s/docker/java.Dockerfile): Maven build + `flink-agents-dist` and the
  Kafka connector in `lib/` + the application JAR in `usrlib/`.
- **Use the host's Ollama on a laptop.** The in-cluster Ollama shares the kind node's CPUs with
  Flink and Kafka; in testing it stalled (calls timed out, the runner hung in "Stopping..."). Pods
  reach the host through Docker Desktop:
  `OLLAMA_BASE_URL=http://host.docker.internal:11434 deploy/k8s/deploy.sh python-api`. With it,
  model calls took about 3 seconds.
- `produce.sh --consume` waits for messages. A consumer with a short `--timeout-ms` can exit
  before it has fetched anything and print nothing; `kafka-get-offsets.sh` shows how many records
  a topic really holds.

Verified on kind (Kubernetes 1.34, Flink operator 1.16.1, Strimzi 1.3.1): all three apps triage
the sample records into `triage-results`; model failures end in `triage-dead-letter` after their
retries; redeployments that re-read the topic produce no duplicate incidents (also across the
Python and Java apps); and an upgrade under `upgradeMode: savepoint` takes a savepoint and
resumes from it without reprocessing.

## Gotchas found while building this

- **uv's standalone Python makes the Pemja JVM die without an error** (macOS). Use a system or
  pyenv interpreter; the project enforces it.
- **PyFlink 2.3: `with_idleness()` must come before `with_timestamp_assigner()`.** In the other
  order the assigner is dropped and event-time windows fail with "Record has Java Long.MIN_VALUE
  timestamp".
- **`InputEvent.input` arrives as a `dict`** in Python actions, not as the object you put in the
  stream: validate it (`LogRecord.model_validate`).
- **A tool that raises only tells the model "execute failed".** Return an explicit status instead.
- **The Java Ollama setup has no temperature or native JSON format** in 0.4; results vary more
  than in Python.
- **The Java tool name is the method name**: `lookup_known_issue`, so the shared prompt works.
- **`kind load docker-image` can fail** with "failed to detect containerd snapshotter";
  `up.sh` falls back to importing the image into the node's containerd.
