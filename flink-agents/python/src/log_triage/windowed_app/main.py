"""Aggregate before the agent: one agent run per source per unusual 1-minute window.

    uv run python -m log_triage.windowed_app.main --input sample_burst.jsonl

Event time comes from each record's ``ts``; records may arrive up to 30 seconds out of
order. Windows are summarised in code (log_triage.windowing), and only unusual ones reach
the same LogTriageAgent as the per-record apps. See docs/production/04-time.md.
"""

from pyflink.common import Duration, WatermarkStrategy
from pyflink.common.time import Time
from pyflink.common.watermark_strategy import TimestampAssigner
from pyflink.datastream.functions import ProcessWindowFunction
from pyflink.datastream.window import TumblingEventTimeWindows

from flink_agents.api.execution_environment import AgentsExecutionEnvironment

from log_triage import triage_logic as logic, windowing
from log_triage.api_app.agent import LogTriageAgent
from log_triage.config import configure, export_defaults
from log_triage.runtime import add_connector_jars, log_records, parse_args, stream_env, write_results


class RecordTime(TimestampAssigner):
    """Event time: when the log line was written, not when Flink reads it."""

    def extract_timestamp(self, value, record_timestamp) -> int:
        return int(logic.event_time(value.ts).timestamp() * 1000)


class Summarise(ProcessWindowFunction):
    def process(self, key, context, elements):
        window = context.window()
        yield windowing.summarise(key, window.start, window.end, list(elements))


def main() -> None:
    args = parse_args("Windowed log-triage agent")
    export_defaults()

    env = stream_env()
    add_connector_jars(env, args)
    agents_env = AgentsExecutionEnvironment.get_execution_environment(env)
    configure(agents_env)

    # Order matters in PyFlink 2.3: with_idleness() after with_timestamp_assigner() drops
    # the assigner, and the window then fails with "Record has Java Long.MIN_VALUE timestamp".
    watermarks = (
        WatermarkStrategy.for_bounded_out_of_orderness(Duration.of_seconds(30))
        .with_idleness(Duration.of_minutes(1))  # a quiet partition must not hold back time
        .with_timestamp_assigner(RecordTime())
    )
    window_records = (
        log_records(env, args)
        .assign_timestamps_and_watermarks(watermarks)
        .key_by(lambda r: r.source)
        .window(TumblingEventTimeWindows.of(Time.minutes(1)))
        .process(Summarise())
        .filter(windowing.looks_unusual)
        .map(windowing.as_record)
    )

    results = (
        agents_env.from_datastream(input=window_records, key_selector=lambda r: r.source)
        .apply(LogTriageAgent())
        .to_datastream()
    )
    write_results(results, args)
    agents_env.execute("log-triage (windowed)")


if __name__ == "__main__":
    main()
