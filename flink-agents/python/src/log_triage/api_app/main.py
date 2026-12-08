"""Run the direct-Python-API log-triage agent as a remote-style job on a local MiniCluster.

    uv run python -m log_triage.api_app.main                  # deployment-only check
    uv run python -m log_triage.api_app.main --input FILE     # behaviour run (TODOs filled)
    uv run python -m log_triage.api_app.main --kafka-bootstrap HOST:9092 --connector-jar JAR
"""

from flink_agents.api.core_options import AgentExecutionOptions
from flink_agents.api.execution_environment import AgentsExecutionEnvironment
from log_triage.api_app import agent as agent_module
from log_triage.api_app.agent import LogTriageAgent
from log_triage.runtime import (
    add_connector_jars,
    log_records,
    parse_args,
    require_filled,
    stream_env,
    write_results,
)


def main() -> None:
    args = parse_args("Direct-Python-API log-triage agent")
    if args.input:
        require_filled(agent_module.OLLAMA_MODEL, f"{agent_module.__name__}.OLLAMA_MODEL")

    env = stream_env()
    add_connector_jars(env, args)
    agents_env = AgentsExecutionEnvironment.get_execution_environment(env)
    agents_env.get_config().set(AgentExecutionOptions.NUM_ASYNC_THREADS, 2)

    results = (
        agents_env.from_datastream(
            input=log_records(env, args), key_selector=lambda r: r.source
        )
        .apply(LogTriageAgent())
        .to_datastream()
    )
    write_results(results, args)
    agents_env.execute("log-triage (Python API)")


if __name__ == "__main__":
    main()
