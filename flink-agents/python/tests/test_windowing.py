"""Window summaries, tested without Flink."""

from datetime import datetime, timezone

from log_triage import windowing
from log_triage.types import LogRecord

START = int(datetime(2026, 12, 8, 9, tzinfo=timezone.utc).timestamp() * 1000)


def records(*messages: str) -> list[LogRecord]:
    return [LogRecord(source="orders", message=m) for m in messages]


def test_similar_errors_share_a_template() -> None:
    assert windowing.template("refused :5432 (attempt 1)") == windowing.template("refused :5432 (attempt 3)")


def test_quiet_window_is_not_sent_to_the_agent() -> None:
    summary = windowing.summarise("orders", START, START + 60_000, records("INFO ok", "ERROR one"))
    assert summary["errors"] == 1 and not windowing.looks_unusual(summary)


def test_error_burst_becomes_one_record_for_the_agent() -> None:
    burst = records(*[f"ERROR connection refused (attempt {i})" for i in range(5)], "INFO ok")
    summary = windowing.summarise("orders", START, START + 60_000, burst)
    assert windowing.looks_unusual(summary)
    assert summary["top_error_templates"] == [("ERROR connection refused (attempt <n>)", 5)]
    record = windowing.as_record(summary)
    assert record.id == "orders@2026-12-08T09:00:00+00:00"
    assert record.ts == "2026-12-08T09:01:00+00:00"
    assert "6 records, 5 errors" in record.message


def test_a_single_critical_line_is_enough() -> None:
    summary = windowing.summarise("orders", START, START + 60_000, records("FATAL disk full"))
    assert windowing.looks_unusual(summary)
