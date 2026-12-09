---
title: "Lesson 1: A Workflow Agent"
description: "Actions triggered by events, one run per record, runs per key never overlap. No model."
order: 1
---

# Lesson 1: A Workflow Agent

**Goal:** see the Flink Agents execution model before any model is involved.
**File:** [`lessons: l01_workflow_agent.py`](../python/src/flink_lessons/l01_workflow_agent.py),
runner in [`common.py`](../python/src/flink_lessons/common.py)

## The idea

A Flink Agents agent is a class whose **actions** run when an **event** of a given type arrives.
Each stream record starts one **run** with an `InputEvent`. Actions send more events, and the
run ends when no event is left. Every `OutputEvent` goes to the output stream.

The agent is applied to a **keyed** stream: `from_datastream(stream, key_selector)`. Records of
the same key are processed in order, one run at a time, by the same parallel instance. That
gives each key its own memory ([lesson 7](07-memory.md)) and no races between runs of one key.

Every lesson here is a real Flink job on a local MiniCluster: `common.run()` builds the
stream, applies the agent and collects the outputs.

## The code

<!-- excerpt: ../python/src/flink_lessons/l01_workflow_agent.py#LevelAgent -->
```python
class LevelAgent(Agent):
    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def classify(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input  # the stream element: here a dict
        level = next((lvl for lvl in LEVELS if record["message"].startswith(lvl)), "UNKNOWN")
        ctx.send_event(OutputEvent(output={"id": record["id"], "source": record["source"], "level": level}))
```

<!-- excerpt: ../python/src/flink_lessons/common.py#run -->
```python
def run(
    agent,
    inputs: list[dict] | Path,
    key: str = "source",
    setup: Callable[[AgentsExecutionEnvironment], None] | None = None,
    checkpoint_ms: int | None = None,
    pace_s: float = 0,
) -> list:
    """Run `agent` over `inputs` keyed by `inputs[key]`; return the outputs, in arrival order."""
    export_defaults()
    env = stream_env()
    if checkpoint_ms:
        # Through the API: passing a pyflink Configuration to the environment (either way)
        # broke the Python embedded in the JVM ("No module named 'pemja'") in our runs.
        env.enable_checkpointing(checkpoint_ms)
    agents_env = AgentsExecutionEnvironment.get_execution_environment(env)
    agents_env.get_config().set(AgentExecutionOptions.NUM_ASYNC_THREADS, 2)
    agents_env.add_resource(
        "ollama",
        ResourceType.CHAT_MODEL_CONNECTION,
        ResourceDescriptor(
            clazz=ResourceName.ChatModel.OLLAMA_CONNECTION,
            base_url=setting("OLLAMA_BASE_URL"),
            request_timeout=float(setting("OLLAMA_REQUEST_TIMEOUT")),
        ),
    )
    if setup:
        setup(agents_env)
    if isinstance(inputs, Path):  # a JSON-lines file: a source that checkpoints its position
        source = FileSource.for_record_stream_format(StreamFormat.text_line_format(), f"file://{inputs}").build()
        stream = env.from_source(source, WatermarkStrategy.no_watermarks(), "records").map(json.loads)
        inputs = records(inputs)
    else:
        stream = env.from_collection(inputs)
    if pace_s:  # one record every pace_s seconds, so checkpoints complete between records
        stream = stream.map(lambda r: (time.sleep(pace_s), r)[1])
    outputs = agents_env.from_datastream(stream, key_selector=lambda r: r[key]).apply(agent).to_datastream()
    started = time.time()
    collected = list(outputs.execute_and_collect())
    print(f"--- job finished: {len(inputs)} inputs, {len(collected)} outputs, {time.time() - started:.0f}s")
    return collected
```

## Run it

```bash
cd python
uv run python -m flink_lessons.l01_workflow_agent
```

```text
--- job finished: 6 inputs, 6 outputs, 8s
{'id': 'r1', 'source': 'payments-api', 'level': 'WARN'}
{'id': 'r2', 'source': 'search', 'level': 'INFO'}
{'id': 'r3', 'source': 'orders', 'level': 'ERROR'}
{'id': 'r4', 'source': 'auth', 'level': 'WARN'}
{'id': 'r5', 'source': 'orders', 'level': 'ERROR'}
{'id': 'r6', 'source': 'payments-api', 'level': 'ERROR'}
```

Eight seconds for six string checks: almost all of it is starting the MiniCluster and the
Python interpreter embedded in the JVM. A running job processes records in milliseconds.

## What can go wrong

The first run failed with:

```text
pemja.core.PythonException: <class 'AttributeError'>: module '__main__' has no attribute 'LevelAgent'
```

Actions run in a Python interpreter **inside the Flink JVM** (Pemja), which imports them by
module name. A class defined in the script you run is in `__main__`, which that interpreter
can't import. Every lesson therefore ends with:

```python
if __name__ == "__main__":
    from flink_lessons.l01_workflow_agent import main

    main()
```

so the agent is defined in an importable module. For the same reason the lessons live in
`src/`, which `stream_env()` puts on the JVM's `PYTHONPATH`.

## In the other frameworks

- **PydanticAI** ([lesson 1](../../pydantic-ai/docs/01-hello-agent.md)): an agent is called by
  your code, once per request. Nothing is keyed, and two requests for the same user can run at once.
- **LangGraph** ([lesson 1](../../langgraph/docs/01-graph-basics.md)): nodes linked by explicit
  edges, invoked by your code; a thread id plays the role of a key, but nothing stops two
  invocations of one thread at once.

**Next:** [Lesson 2: Chat models and prompts](02-chat-models-and-prompts.md)
