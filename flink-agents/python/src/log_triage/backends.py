"""Small local stand-ins for the systems a real triage agent talks to.

- The known-issue catalogue (read-only) behind the ``lookup_known_issue`` tool.
- An incident store with idempotency keys, for the side effect of opening an incident.

Both are files so the example runs anywhere without extra services. Replace them with
your issue tracker and incident system; keep the contracts: the lookup never raises,
and ``open_incident`` creates at most one incident per idempotency key.
"""

from __future__ import annotations

import fcntl
import json
import os
import uuid
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
KNOWN_ISSUES_FILE = Path(os.environ.get("LOG_TRIAGE_KNOWN_ISSUES", PACKAGE_DIR / "known_issues.json"))
INCIDENTS_FILE = Path(
    os.environ.get("LOG_TRIAGE_INCIDENTS", PACKAGE_DIR.parents[1] / "out" / "incidents.jsonl")
)


def lookup_known_issue(source: str, description: str) -> str:
    """Look up known issues for a log source.

    Parameters
    ----------
    source : str
        The log record's source, e.g. payments-api.
    description : str
        A short description of the problem in the record.
    """
    # Never raises: a tool that raises only tells the model "execute failed".
    # An explicit status lets the agent's rules handle the failure (page 7).
    try:
        issues = json.loads(KNOWN_ISSUES_FILE.read_text())
    except (OSError, ValueError) as error:
        return json.dumps({"status": "unavailable", "error": str(error)[:200]})
    text = description.lower()
    for issue in issues:
        if source in issue["sources"] and any(k in text for k in issue["keywords"]):
            return json.dumps({"status": "found", "id": issue["id"], "summary": issue["summary"]})
    return json.dumps({"status": "not_found"})


def _read_incidents() -> list[dict]:
    if not INCIDENTS_FILE.exists():
        return []
    return [json.loads(line) for line in INCIDENTS_FILE.read_text().splitlines() if line]


def find_incident(idempotency_key: str) -> str | None:
    for incident in _read_incidents():
        if incident["idempotency_key"] == idempotency_key:
            return incident["id"]
    return None


def open_incident(idempotency_key: str, source: str, summary: str) -> str:
    """Create an incident, or return the existing one for this idempotency key."""
    INCIDENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with INCIDENTS_FILE.open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        existing = find_incident(idempotency_key)
        if existing is not None:
            return existing
        incident = {
            "id": f"INC-{uuid.uuid4().hex[:8]}",
            "idempotency_key": idempotency_key,
            "source": source,
            "summary": summary[:300],
        }
        handle.write(json.dumps(incident) + "\n")
        return incident["id"]


def incident_reconciler(idempotency_key: str):
    """For durable execution: after a crash, ask the store what happened instead of
    calling again (page 3)."""

    def reconcile() -> str:
        existing = find_incident(idempotency_key)
        if existing is None:
            raise LookupError(f"no incident for {idempotency_key}")
        return existing

    return reconcile
