"""Aggregate before the agent (docs/production/04-time.md).

Instead of one agent run per log line, the windowed app keys records by source, groups
them into 1-minute event-time windows, and sends the agent one summary per window, and
only for windows that look unusual. The summary is computed in code; the agent interprets it.

The functions here are plain Python; windowed_app/main.py wires them into Flink.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone

from log_triage import triage_logic as logic
from log_triage.types import LogRecord

ERROR_LEVELS = ("ERROR", "FATAL")
MIN_ERRORS = 3  # a window with fewer errors than this (and nothing critical) is not sent
EXAMPLES = 3

_VARIABLE = re.compile(r"\b[0-9a-f]{4,}\b|\d+")


def template(message: str) -> str:
    """The message with numbers and ids removed: similar lines share a template."""
    return _VARIABLE.sub("<n>", message)


def summarise(source: str, start_ms: int, end_ms: int, records: list[LogRecord]) -> dict:
    errors = [r for r in records if r.message.startswith(ERROR_LEVELS) or logic.is_critical(r.message)]
    templates = Counter(template(r.message) for r in errors)
    return {
        "source": source,
        "window_start": datetime.fromtimestamp(start_ms / 1000, timezone.utc).isoformat(),
        "window_end": datetime.fromtimestamp(end_ms / 1000, timezone.utc).isoformat(),
        "records": len(records),
        "errors": len(errors),
        "critical": any(logic.is_critical(r.message) for r in records),
        "top_error_templates": templates.most_common(EXAMPLES),
        "examples": [r.message for r in errors[:EXAMPLES]],
    }


def looks_unusual(summary: dict) -> bool:
    return summary["critical"] or summary["errors"] >= MIN_ERRORS


def as_record(summary: dict) -> LogRecord:
    """The summary as the record the agent triages: facts computed in code, then examples."""
    lines = [
        f"WINDOW SUMMARY {summary['window_start']} to {summary['window_end']}: "
        f"{summary['records']} records, {summary['errors']} errors.",
        "Most frequent error templates: "
        + "; ".join(f"{count}x {tpl}" for tpl, count in summary["top_error_templates"]),
        "Examples:",
        *summary["examples"],
    ]
    return LogRecord(
        source=summary["source"],
        message="\n".join(lines),
        ts=summary["window_end"],
        id=f"{summary['source']}@{summary['window_start']}",
    )
