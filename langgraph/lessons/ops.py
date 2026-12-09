"""The small, fake operations world the lessons work in.

Alerts come from the Flink Agents log-triage job (see ../../pipeline/). This module holds:
- `Alert` / `Incident`: a triage result as Flink writes it, and the incident built from it;
- lookups the agent can call as tools: recent deploys, runbooks, error rates;
- `Diagnosis` and `Remediation`: what the model must return;
- `execute_action`: the one real side effect, idempotent by key (lesson 9).
"""

from __future__ import annotations

import fcntl
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT.parent / "pipeline" / "samples"
OUT = ROOT / "out"


class Alert(BaseModel):
    """A Flink triage result (pipeline/samples/triage_results.jsonl). Extra fields ignored."""

    model_config = ConfigDict(extra="ignore")

    record_id: str
    source: str
    event_time: str
    label: Literal["alert", "noise"]
    reason: str
    known_issue_status: str
    decided_by: str
    incident_id: str | None = None


class Incident(BaseModel):
    """What the workflow works on: an incident Flink opened, joined with its triage result."""

    incident_id: str
    service: str
    message: str  # the original log line (Flink stores it as the incident summary)
    record_id: str
    event_time: str
    triage_reason: str
    decided_by: str


def load_incidents(samples: Path = SAMPLES) -> list[Incident]:
    """Alerts with an incident. Noise, and alerts matching a known issue, never get here."""
    summaries = {}
    for line in (samples / "incidents.jsonl").read_text().splitlines():
        record = json.loads(line)
        summaries[record["id"]] = record["summary"]
    incidents = []
    for line in (samples / "triage_results.jsonl").read_text().splitlines():
        record = json.loads(line)
        if record.get("kind", "result") != "result":
            continue
        alert = Alert.model_validate(record)
        if alert.label == "alert" and alert.incident_id in summaries:
            incidents.append(
                Incident(
                    incident_id=alert.incident_id,
                    service=alert.source,
                    message=summaries[alert.incident_id],
                    record_id=alert.record_id,
                    event_time=alert.event_time,
                    triage_reason=alert.reason,
                    decided_by=alert.decided_by,
                )
            )
    return incidents


# --- What the agent can look up --------------------------------------------------------

Service = Literal["orders", "payments-api", "auth", "search"]  # an enum in the tool schemas

DEPLOYS = {
    "orders": ["v4.2.0 deployed 2026-12-08T08:52Z: new OrderExporter batch size (1k -> 50k)"],
    "payments-api": ["v7.9.3 deployed 2026-12-05T14:00Z: dependency bumps"],
    "auth": [],
    "search": ["v2.1.0 deployed 2026-12-07T22:10Z: shard rebalancing"],
}

RUNBOOKS = {
    "orders": (
        "OutOfMemoryError in OrderExporter: usually a batch-size change; roll back the last "
        "deploy. Connection refused to postgres-primary: check the primary; if it is down, fail "
        "over to the replica."
    ),
    "payments-api": (
        "Capture failures: check the payment provider status page first. If the provider is "
        "fine and a deploy happened within the hour, roll back. Otherwise escalate to payments on-call."
    ),
    "auth": "Expired tokens are expected after mobile background refresh (KI-317). No action.",
    "search": "Slow queries during the nightly rebuild (KI-205) need no action.",
}

DATABASES = {
    "orders": "postgres-primary: DOWN since 08:59:40Z (host unreachable from 3 of 3 probes); "
    "postgres-replica: healthy, replication lag 2s",
    "payments-api": "payments-db: healthy",
}

ERROR_RATES = {"orders": 0.31, "payments-api": 0.04, "auth": 0.0, "search": 0.01}


def recent_deploys(service: str) -> str:
    deploys = DEPLOYS.get(service)
    if deploys is None:
        return f"unknown service {service!r}"
    return "; ".join(deploys) or "no deploys in the last 7 days"


def runbook(service: str) -> str:
    return RUNBOOKS.get(service, f"no runbook for {service!r}: escalate")


def db_status(service: str) -> str:
    return DATABASES.get(service, f"{service!r} has no database")


def error_rate(service: str) -> str:
    rate = ERROR_RATES.get(service)
    return f"unknown service {service!r}" if rate is None else f"{rate:.0%} of requests failing"


# --- What the model returns ------------------------------------------------------------


class Diagnosis(BaseModel):
    cause: Literal["bad_deploy", "dependency_down", "capacity", "known_issue", "unknown"]
    summary: str = Field(description="One sentence, citing the evidence")


class Remediation(BaseModel):
    action: Literal["rollback", "failover_db", "scale_up", "restart", "escalate", "none"]
    target: str = Field(description="The service the action applies to")
    rationale: str


# --- The side effect -------------------------------------------------------------------


def actions_file() -> Path:
    return Path(os.getenv("ACTIONS_FILE", OUT / "actions.jsonl"))


def find_action(key: str) -> dict | None:
    path = actions_file()
    if not path.exists():
        return None
    for line in path.read_text().splitlines():
        record = json.loads(line)
        if record["key"] == key:
            return record
    return None


def execute_action(key: str, remediation: Remediation) -> dict:
    """Pretend to roll back / fail over. Idempotent: the same key never acts twice."""
    path = actions_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        existing = find_action(key)
        if existing is not None:
            return existing | {"repeated": True}
        record = {"key": key, "action": remediation.action, "target": remediation.target}
        handle.write(json.dumps(record) + "\n")
        print(f"   >>> EXECUTED {remediation.action} on {remediation.target} (key {key})")
        return record | {"repeated": False}


# --- Checkpoints -----------------------------------------------------------------------

CHECKPOINT_TYPES = [Incident, Diagnosis, Remediation]


def checkpoint_serde() -> JsonPlusSerializer:
    """Checkpoints are deserialized into Python objects, so whoever can write to the store
    could make the loader build arbitrary types. LangGraph 1.3 warns about types it was not
    told about, and will block them in a future version: this is the explicit allowlist."""
    return JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES)


@contextmanager
def open_checkpointer(path: Path | str):
    """A SQLite checkpointer that loads back only the types in CHECKPOINT_TYPES."""
    conn = sqlite3.connect(str(path), check_same_thread=False)
    try:
        yield SqliteSaver(conn, serde=checkpoint_serde())
    finally:
        conn.close()
