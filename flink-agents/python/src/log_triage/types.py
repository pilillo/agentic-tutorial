"""Input type shared by the YAML and direct-Python examples."""

from pydantic import BaseModel


class LogRecord(BaseModel):
    """One log event entering the agent.

    ``source`` is the Flink key (component/host): every record with the same ``source``
    sees the same short-term memory (Flink keyed state).

    ``ts`` is when the log line was written (ISO 8601); the agent reasons with it rather
    than with the processing time. ``id`` is the record's own id, used to deduplicate
    side effects; without one, a hash of the content is used.
    """

    source: str
    message: str
    ts: str | None = None
    id: str | None = None
