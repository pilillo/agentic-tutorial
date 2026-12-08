"""Run the YAML-defined log-triage agent as a remote-style job on a local MiniCluster.

    uv run python -m log_triage.yaml_app.main                         # deployment-only check
    uv run python -m log_triage.yaml_app.main --input sample_records.jsonl
    uv run python -m log_triage.yaml_app.main --kafka-bootstrap HOST:9092 --connector-jar JAR
"""

import os
import tempfile
from pathlib import Path

from flink_agents.api.execution_environment import AgentsExecutionEnvironment

from log_triage.config import configure, export_defaults
from log_triage.runtime import (
    add_connector_jars,
    log_records,
    parse_args,
    stream_env,
    write_results,
)

AGENT_YAML = Path(__file__).with_name("agent.yaml")
AGENT_NAME = "log_triage_agent"


def expanded_yaml() -> Path:
    """agent.yaml with ${VARIABLES} expanded: the Flink Agents loader doesn't expand them."""
    export_defaults()
    handle = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False)
    with handle:
        handle.write(os.path.expandvars(AGENT_YAML.read_text()))
    return Path(handle.name)


def main() -> None:
    args = parse_args("YAML-defined log-triage agent")

    env = stream_env()
    add_connector_jars(env, args)
    agents_env = AgentsExecutionEnvironment.get_execution_environment(env)
    configure(agents_env)
    agents_env.load_yaml(expanded_yaml())

    results = (
        agents_env.from_datastream(
            input=log_records(env, args), key_selector=lambda r: r.source
        )
        .apply(AGENT_NAME)
        .to_datastream()
    )
    write_results(results, args)
    agents_env.execute("log-triage (YAML API)")


if __name__ == "__main__":
    main()
