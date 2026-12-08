"""Flink plumbing shared by both Python entry points."""

from __future__ import annotations

import argparse
import json
import os
import sysconfig
from pathlib import Path

from pyflink.common import Types, WatermarkStrategy
from pyflink.common.serialization import SimpleStringSchema
from pyflink.datastream import DataStream, StreamExecutionEnvironment
from pyflink.datastream.connectors.file_system import FileSource, StreamFormat
from pyflink.datastream.connectors.kafka import (
    KafkaOffsetsInitializer,
    KafkaRecordSerializationSchema,
    KafkaSink,
    KafkaSource,
)

from log_triage.types import LogRecord

def stream_env() -> StreamExecutionEnvironment:
    """Local MiniCluster environment that can see this project's Python environment.

    The Flink Agents runtime runs Python Actions/Resources in an embedded (Pemja)
    interpreter inside the Flink JVM, which only finds packages through ``PYTHONPATH``
    (see the Flink Agents setup docs, "Configure PYTHONPATH"). PyFlink starts that JVM
    as a child process, so exporting it here, before the environment is created, is
    enough for local runs. ``src`` is listed explicitly because ``PYTHONPATH`` entries
    do not process the ``.pth`` file of the editable install. On a real cluster, set
    ``PYTHONPATH`` for the TaskManagers instead (the Kubernetes image does).
    """
    site_packages = sysconfig.get_paths()["purelib"]
    src_root = str(Path(__file__).resolve().parents[1])
    entries = [site_packages, src_root, os.environ.get("PYTHONPATH", "")]
    os.environ["PYTHONPATH"] = os.pathsep.join(e for e in entries if e)

    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(1)
    return env


def parse_args(description: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=description)
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--input",
        help=(
            "JSON-lines file of LogRecord objects (local path or URI). Omit both --input "
            "and --kafka-bootstrap for a deployment-only check with an empty bounded "
            "source (no Action, Tool, or model is invoked)."
        ),
    )
    source.add_argument(
        "--kafka-bootstrap",
        help=(
            "Kafka bootstrap servers. Reads LogRecord JSON values from --input-topic and "
            "writes results as JSON to --output-topic. Needs the flink-sql-connector-kafka "
            "JAR on the classpath (in lib/ in the Kubernetes image, or via --connector-jar)."
        ),
    )
    parser.add_argument("--input-topic", default="log-records")
    parser.add_argument("--output-topic", default="triage-results")
    parser.add_argument("--dead-letter-topic", default="triage-dead-letter")
    parser.add_argument("--group-id", default="log-triage")
    parser.add_argument(
        "--connector-jar",
        action="append",
        default=[],
        help="Extra connector JAR for local runs (repeatable), e.g. flink-sql-connector-kafka.",
    )
    return parser.parse_args()


def add_connector_jars(env: StreamExecutionEnvironment, args: argparse.Namespace) -> None:
    if args.connector_jar:
        env.add_jars(*(f"file://{Path(j).resolve()}" for j in args.connector_jar))


def log_records(env: StreamExecutionEnvironment, args: argparse.Namespace) -> DataStream:
    """LogRecord stream: empty (deployment check), a JSON-lines file, or a Kafka topic.

    With Kafka, the job is unbounded: it stays RUNNING and invokes the agent for every
    record. Produce records keyed by ``source`` (deploy/k8s/produce.sh does), so that
    records from one source stay in one partition, in order.
    """
    if args.kafka_bootstrap:
        source = (
            KafkaSource.builder()
            .set_bootstrap_servers(args.kafka_bootstrap)
            .set_topics(args.input_topic)
            .set_group_id(args.group_id)
            .set_starting_offsets(KafkaOffsetsInitializer.earliest())
            .set_value_only_deserializer(SimpleStringSchema())
            .build()
        )
        lines = env.from_source(source, WatermarkStrategy.no_watermarks(), "log-records")
    elif args.input:
        # A URI (e.g. s3://bucket/records.jsonl, needs the matching Flink filesystem plugin)
        # is used as-is; a plain path is resolved locally.
        uri = args.input if "://" in args.input else f"file://{Path(args.input).resolve()}"
        lines = env.from_source(
            source=FileSource.for_record_stream_format(
                StreamFormat.text_line_format(), uri
            ).build(),
            watermark_strategy=WatermarkStrategy.no_watermarks(),
            source_name="log-records",
        )
    else:
        lines = env.from_collection([], type_info=Types.STRING())
    return lines.map(LogRecord.model_validate_json)


def _kafka_sink(bootstrap: str, topic: str) -> KafkaSink:
    return (
        KafkaSink.builder()
        .set_bootstrap_servers(bootstrap)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic(topic)
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .build()
    )


def write_results(results: DataStream, args: argparse.Namespace) -> None:
    """Print the outputs, or split them by kind into the results and dead-letter topics.

    Every output is a dict with ``kind`` = ``result`` or ``dead_letter``
    (see log_triage.triage_logic).
    """
    def to_json(stream: DataStream) -> DataStream:
        return stream.map(lambda r: json.dumps(r, default=str), output_type=Types.STRING())

    if not args.kafka_bootstrap:
        to_json(results).print()
        return
    to_json(results.filter(lambda r: r.get("kind") == "result")).sink_to(
        _kafka_sink(args.kafka_bootstrap, args.output_topic)
    )
    to_json(results.filter(lambda r: r.get("kind") == "dead_letter")).sink_to(
        _kafka_sink(args.kafka_bootstrap, args.dead_letter_topic)
    )
