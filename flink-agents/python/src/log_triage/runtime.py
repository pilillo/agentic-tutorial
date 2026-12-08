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

PLACEHOLDER = "TODO_REQUIRED_"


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
    parser.add_argument("--group-id", default="log-triage")
    parser.add_argument(
        "--connector-jar",
        action="append",
        default=[],
        help="Extra connector JAR for local runs (repeatable), e.g. flink-sql-connector-kafka.",
    )
    return parser.parse_args()


def require_filled(text: str, where: str) -> None:
    """Refuse a behaviour run while mandatory configuration is still a placeholder."""
    if PLACEHOLDER in text:
        raise SystemExit(
            f"{where} still contains {PLACEHOLDER}* placeholders; fill them before "
            "running with --input (deployment-only runs are allowed without them)."
        )


def add_connector_jars(env: StreamExecutionEnvironment, args: argparse.Namespace) -> None:
    if args.connector_jar:
        env.add_jars(*(f"file://{Path(j).resolve()}" for j in args.connector_jar))


def log_records(env: StreamExecutionEnvironment, args: argparse.Namespace) -> DataStream:
    """LogRecord stream: empty (deployment check), a JSON-lines file, or a Kafka topic.

    With Kafka, the job is unbounded: it stays RUNNING and invokes the agent for every
    record. While the Action/Tool bodies are skeletons, the first record fails the job
    with NotImplementedError.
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


def write_results(results: DataStream, args: argparse.Namespace) -> None:
    """Print results, or write them as JSON strings to the Kafka output topic.

    TODO(user): replace json.dumps once emit_triage_result defines the result shape.
    """
    if not args.kafka_bootstrap:
        results.print()
        return
    sink = (
        KafkaSink.builder()
        .set_bootstrap_servers(args.kafka_bootstrap)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic(args.output_topic)
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .build()
    )
    results.map(lambda r: json.dumps(r, default=str), output_type=Types.STRING()).sink_to(sink)
