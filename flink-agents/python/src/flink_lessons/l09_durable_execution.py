"""Lesson 9: durable execution. A side effect that survives a job restart, done once.

When a Flink job fails, it restarts from its last checkpoint and replays the records after
it, so actions run again. `ctx.durable_execute(func, *args, durable_id=...)` records func's
result in an *action state store* (Kafka here). On replay, the same call with the same
`durable_id` returns the stored result instead of calling `func` again.

The job crashes once, on purpose, right after opening a ticket for r3. Flink restarts it
and the records are processed again. The lesson runs twice: without a store (every replayed
record opens its ticket again), then with the Kafka store.

Run:  docker run -d --name lt-kafka -p 9092:9092 apache/kafka:3.9.0
      uv run python -m flink_lessons.l09_durable_execution
"""

import json
import shutil
import threading
import time
import uuid
from collections import Counter
from pathlib import Path

from flink_agents.api.agents.agent import Agent
from flink_agents.api.core_options import AgentConfigOptions
from flink_agents.api.decorators import action
from flink_agents.api.execution_environment import AgentsExecutionEnvironment
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.runner_context import RunnerContext

from pyflink.common import Duration, WatermarkStrategy
from pyflink.datastream.connectors.file_system import FileSource, StreamFormat

from flink_lessons.common import PROJECT, records
from log_triage.config import export_defaults
from log_triage.runtime import stream_env

OUT = PROJECT / "out"
TICKETS = OUT / "l09_tickets.log"  # one line per call that really opened a ticket
CRASHED = OUT / "l09_crashed"  # the crash happens once: when this file doesn't exist yet
KAFKA = "localhost:9092"


def open_ticket(record_id: str) -> str:
    """The side effect: pretend to call a ticketing API."""
    with TICKETS.open("a") as handle:
        handle.write(record_id + "\n")
    return f"TCK-{record_id}"


class DurableAgent(Agent):
    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def handle(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input
        ticket = ctx.durable_execute(open_ticket, record["id"], durable_id=f"ticket:{record['id']}")
        if record["id"] == "r3" and not CRASHED.exists():
            CRASHED.touch()
            raise RuntimeError("simulated crash: the ticket is open, the action isn't finished")
        ctx.send_event(OutputEvent(output={"id": record["id"], "ticket": ticket}))


def with_kafka_store(agents_env) -> None:
    config = agents_env.get_config()
    config.set(AgentConfigOptions.ACTION_STATE_STORE_BACKEND, "kafka")
    config.set(AgentConfigOptions.KAFKA_BOOTSTRAP_SERVERS, KAFKA)
    config.set(AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC, f"l09-action-state-{uuid.uuid4().hex[:6]}")
    config.set(AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC_NUM_PARTITIONS, 1)
    config.set(AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC_REPLICATION_FACTOR, 1)


def drip(folder: Path, every_s: float, start_after_s: float = 8) -> None:
    """Write one record per file, every `every_s` seconds: an unbounded, slow source.

    Between files the job is idle, so checkpoints complete; the crash at r3 then restarts
    the job from a checkpoint taken after r2, as it would with a real Kafka topic.
    """
    time.sleep(start_after_s)  # the job takes a few seconds to start: begin once it runs
    for record in records():
        (folder / f"{record['id']}.jsonl").write_text(json.dumps(record) + "\n")
        time.sleep(every_s)


def attempt(title: str, store: bool) -> None:
    print(f"\n{title}")
    OUT.mkdir(exist_ok=True)
    TICKETS.unlink(missing_ok=True)
    CRASHED.unlink(missing_ok=True)
    folder = OUT / "l09_input"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()

    export_defaults()
    env = stream_env()
    env.enable_checkpointing(500)  # with checkpointing on, the default restart strategy retries
    agents_env = AgentsExecutionEnvironment.get_execution_environment(env)
    if store:
        with_kafka_store(agents_env)
    source = (
        FileSource.for_record_stream_format(StreamFormat.text_line_format(), f"file://{folder}")
        .monitor_continuously(Duration.of_millis(500))  # unbounded: keeps watching the folder
        .build()
    )
    stream = env.from_source(source, WatermarkStrategy.no_watermarks(), "records").map(json.loads)
    outputs = agents_env.from_datastream(stream, key_selector=lambda r: r["source"]).apply(DurableAgent()).to_datastream()

    threading.Thread(target=drip, args=(folder, 3.0), daemon=True).start()
    collected = []
    with outputs.execute_and_collect() as results:
        for output in results:
            collected.append(output["id"])
            if len(collected) == len(records()):
                break  # the source never ends: stop once every record has an output
    print(f"   outputs: {sorted(collected)}")
    calls = Counter(TICKETS.read_text().split())
    print(f"   open_ticket calls: {dict(sorted(calls.items()))}")


def main() -> None:
    attempt("without an action state store", store=False)
    attempt("with the Kafka action state store", store=True)


if __name__ == "__main__":
    from flink_lessons.l09_durable_execution import main

    main()
