"""Shared plumbing for the Flink Agents lessons.

Every lesson is a real Flink job: records go into a DataStream, the agent is applied with
`from_datastream(...).apply(agent).to_datastream()`, and the job runs on a local MiniCluster.
`execute_and_collect()` brings the outputs back to this process so the lesson can print them.

The model is a local Ollama (`OLLAMA_MODEL`, default qwen3:1.7b), declared once here as the
resource "ollama"; each lesson's agent declares its own chat model *setup* that points at it.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from pathlib import Path

from flink_agents.api.core_options import AgentExecutionOptions
from pyflink.common import WatermarkStrategy
from pyflink.datastream.connectors.file_system import FileSource, StreamFormat
from flink_agents.api.execution_environment import AgentsExecutionEnvironment
from flink_agents.api.resource import ResourceDescriptor, ResourceName, ResourceType

from log_triage.config import export_defaults, setting
from log_triage.runtime import stream_env

PROJECT = Path(__file__).resolve().parents[2]
SAMPLES = PROJECT / "sample_records.jsonl"


def records(path: Path = SAMPLES) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def model_name() -> str:
    return "scripted" if os.getenv("LESSON_MODEL") == "scripted" else setting("OLLAMA_MODEL")


def chat_setup(**options) -> ResourceDescriptor:
    """The chat model setup every lesson uses: Ollama, or the scripted model offline.

    LESSON_MODEL=scripted swaps in flink_lessons.testing.ScriptedModel (lesson 13), the way
    MODEL=test does in the PydanticAI and LangGraph projects. The descriptor is built when
    the job's plan is built, in this process, so the variable only needs to be set here.
    """
    if os.getenv("LESSON_MODEL") == "scripted":
        return ResourceDescriptor(clazz="flink_lessons.testing.ScriptedModel", connection="ollama", model="scripted", **options)
    return ResourceDescriptor(
        clazz=ResourceName.ChatModel.OLLAMA_SETUP, connection="ollama", model=model_name(), temperature=0, think=False, **options
    )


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
