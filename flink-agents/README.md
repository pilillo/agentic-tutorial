# Flink Agents playground: log incident triage

> Part of the [agentic tutorial](../README.md). New to agents? Start with the
> [PydanticAI track](../pydantic-ai-tutorial/README.md). This folder is a **scaffold**: the agent graph,
> runners and deployment work, but the Action and Tool bodies are still TODO (see
> [User must provide](#user-must-provide)).

Apache Flink Agents **0.4.0** on Flink **2.3.0**. The same Workflow Agent is defined three ways:

| Example | Definition | Code | Entry point |
|---|---|---|---|
| YAML API | `python/src/log_triage/yaml_app/agent.yaml` | `yaml_app/actions.py`, `yaml_app/tools.py` | `python -m log_triage.yaml_app.main` |
| Direct Python API | `python/src/log_triage/api_app/agent.py` | same file | `python -m log_triage.api_app.main` |
| Direct Java API | `java/src/main/java/org/example/logtriage/LogTriageAgent.java` | same file | `org.example.logtriage.Main` |

## Agent graph

```text
LogRecord(source, message), keyed by source
  input ──> triage_log (custom) ── ChatRequestEvent(model=chat_model) ──> chat_model_action (built-in)
            chat_model_action <──> tool_call_action (built-in) ── lookup_known_issue (Tool)
  chat_response ──> emit_triage_result (custom) ──> OutputEvent ──> output DataStream
```

Per-source history lives in the agent's **short-term memory**, which is Flink keyed state for the
record's `source` and persists across records with that key. The chat model is **Ollama**: the
Python implementation in the two Python examples and the Java implementation in the Java example.

## Run (local MiniCluster)

Python (uv + pyenv 3.11.10; `flink-agents` 0.4.0 requires Python < 3.13). PyFlink needs a JDK:

```bash
cd python
uv sync
export JAVA_HOME=$HOME/.sdkman/candidates/java/17.0.7-tem
uv run pytest -q                                   # schema, references, imports, explicit failure
uv run python -m log_triage.yaml_app.main          # deployment-only (empty bounded source)
uv run python -m log_triage.api_app.main           # deployment-only
uv run python -m log_triage.yaml_app.main --input records.jsonl   # after filling the TODOs
```

`stream_env()` in `log_triage/runtime.py` exports `PYTHONPATH` (site-packages + `src`) before the
Flink JVM starts. The embedded Python interpreter inside the JVM finds packages only through it.

Java (JDK 17, Maven):

```bash
cd java
export JAVA_HOME=$HOME/.sdkman/candidates/java/17.0.7-tem
mvn clean compile exec:exec                                  # deployment-only
mvn clean compile exec:exec -Dexec.args="--input records.jsonl"
```

`--input` takes a JSON-lines file of `{"source": "...", "message": "..."}` objects, as a local
path or a URI such as `s3://...`, and refuses to run while any `TODO_REQUIRED_*` placeholder is left.

## Run on Kubernetes (Flink Kubernetes Operator, Strimzi Kafka, kind)

Needs kind >= v0.33.0 (Strimzi 1.3 requires Kubernetes >= 1.32; the cluster uses 1.34.11).

```bash
deploy/k8s/up.sh                  # kind cluster, Flink operator 1.16.1, Strimzi 1.3.1 + Kafka, Ollama, images
deploy/k8s/deploy.sh yaml         # or python-api / java-api; one at a time on a small node
echo '{"source": "api-1", "message": "..."}' | deploy/k8s/produce.sh   # send a record
deploy/k8s/produce.sh --consume   # read triage-results
kubectl -n log-triage delete flinkdeployment --all
deploy/k8s/down.sh
```

- Events flow `log-records` topic -> agent (keyed by `source`) -> `triage-results` topic.
  Kafka is a single KRaft node with ephemeral storage (test only), bootstrap
  `kafka-kafka-bootstrap.log-triage.svc:9092`.
- `deploy/k8s/docker/python.Dockerfile`: `flink:2.3.0-java17` + `flink-python` and
  `flink-sql-connector-kafka` in `lib/` + Python 3.11.10 and `uv.lock` dependencies in `/opt/venv`;
  `PYTHONPATH` is set in the image so the TaskManagers' embedded Python finds the packages.
- `deploy/k8s/docker/java.Dockerfile`: Maven build + `flink-agents-dist-flink-2.3-0.4.0.jar` and
  the Kafka connector in `lib/` (checksum-verified) + the application JAR in `usrlib/`.
- `deploy/k8s/manifests/`: one application-mode `FlinkDeployment` per example, Strimzi `Kafka` and
  two `KafkaTopic`s, and Ollama at `http://ollama.log-triage.svc.cluster.local:11434`. No model is
  pulled: `kubectl -n log-triage exec deploy/ollama -- ollama pull <model>`.
- While the Action/Tool bodies are skeletons, the jobs run but the first record fails them with
  `NotImplementedError`. For a behaviour run, fill the TODOs, point the Ollama connection at the
  in-cluster URL (Python `base_url`, Java `endpoint`) and rebuild.
- `upgradeMode: stateless` discards short-term memory (keyed state) on upgrade; configure
  checkpoints/savepoints and `savepoint`/`last-state` to keep it.

Locally, Kafka mode is `--kafka-bootstrap HOST:9092` (Python also needs
`--connector-jar flink-sql-connector-kafka-5.1.0-2.3.jar`).

## User must provide

- **Ollama configuration**: `model` (all three examples); Java connection `endpoint`. Optional:
  Python `base_url` / `request_timeout`, Java `requestTimeout`.
- **`triage_log`**: what per-source history to keep and how it is bounded/evicted, how the
  messages / `prompt_args` are built, and handling of malformed records.
- **`emit_triage_result`**: result shape, parsing of the model's answer, state write-back, and
  parse-failure handling.
- **`lookup_known_issue`**: request/result contract (currently opaque strings), the backing store
  or service, authentication, and not-found / error behaviour.
- **`triage_prompt`** text and its `{placeholders}`.
- **`LogRecord`** fields beyond `source` / `message`, and the input data.

## Notes

- `python/pyproject.toml` caps `onnxruntime` and `cryptography` on Intel macOS only, because their
  newest releases ship no `macosx_x86_64` wheels.
- The YAML schema used for validation is `python/schemas/flink-agents-0.4.0-yaml-schema.json`,
  taken from the `release-0.4.0` tag. 0.4.0 uses `trigger_conditions` (0.3.x used `listen_to`).
- `java/pom.xml` declares every Flink and Flink Agents artifact as `provided`. A cluster needs
  `flink-agents-dist-flink-2.3` in `$FLINK_HOME/lib`.
