"""Input type shared by the YAML and direct-Python examples."""

from pydantic import BaseModel


class LogRecord(BaseModel):
    """One log event entering the agent.

    ``source`` is the Flink key (component/host): every record with the same
    ``source`` sees the same short-term memory (Flink keyed state).

    TODO(user): extend with the fields your log source actually provides
    (timestamp, level, template id, ...). Only ``source`` is required by the
    framework wiring, as the key selector.
    """

    source: str
    message: str
