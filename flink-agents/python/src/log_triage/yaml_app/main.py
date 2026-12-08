"""Run the YAML-defined log-triage agent as a remote-style job on a local MiniCluster.

    uv run python -m log_triage.yaml_app.main                  # deployment-only check
    uv run python -m log_triage.yaml_app.main --input FILE     # behaviour run (TODOs filled)
    uv run python -m log_triage.yaml_app.main --kafka-bootstrap HOST:9092 --connector-jar JAR
"""

from pathlib import Path

from flink_agents.api.core_options import AgentExecutionOptions
from flink_agents.api.execution_environment import AgentsExecutionEnvironment
from log_triage.runtime import (
    add_connector_jars,
    log_records,
    parse_args,
    require_filled,
    stream_env,
    write_results,
)

AGENT_YAML = Path(__file__).with_name("agent.yaml")
AGENT_NAME = "log_triage_agent"


def main() -> None:
    args = parse_args("YAML-defined log-triage agent")
    if args.input:
        require_filled(AGENT_YAML.read_text(), str(AGENT_YAML))

    env = stream_env()
    add_connector_jars(env, args)
    agents_env = AgentsExecutionEnvironment.get_execution_environment(env)
    # Bound concurrent chat requests so a local Ollama server is not overwhelmed.
    agents_env.get_config().set(AgentExecutionOptions.NUM_ASYNC_THREADS, 2)
    agents_env.load_yaml(AGENT_YAML)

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
