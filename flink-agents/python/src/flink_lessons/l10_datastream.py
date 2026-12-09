"""Lesson 10: the agent is one operator in a Flink job. Filter before it, aggregate after it.

`from_datastream(stream, key_selector)` takes any DataStream; `to_datastream()` gives one
back. Everything Flink offers works on both sides: filters, maps, joins, windows, sinks.
The cheapest model call is the one you don't make: here a plain Flink filter drops INFO
lines before the agent, and a keyed reduce counts the agent's decisions per branch after it.
The windowed log-triage app (log_triage/windowed_app) goes further: it summarises a minute
of logs per service in a window, and only unusual windows reach the model.

Run:  uv run python -m flink_lessons.l10_datastream
"""

import json

from flink_agents.api.execution_environment import AgentsExecutionEnvironment

from flink_lessons.common import records
from flink_lessons.l06_events_and_branching import RoutingAgent
from log_triage.config import export_defaults
from log_triage.runtime import stream_env


def main() -> None:
    export_defaults()
    env = stream_env()
    agents_env = AgentsExecutionEnvironment.get_execution_environment(env)

    logs = env.from_collection(records())
    worth_a_look = logs.filter(lambda r: not r["message"].startswith("INFO"))  # before: plain Flink
    decisions = (
        agents_env.from_datastream(worth_a_look, key_selector=lambda r: r["source"])
        .apply(RoutingAgent())  # lesson 6's agent: rules, no model
        .to_datastream()
    )
    per_branch = (  # after: plain Flink again, a running count per branch
        decisions.map(lambda d: (d["branch"], 1))
        .key_by(lambda pair: pair[0])
        .reduce(lambda a, b: (a[0], a[1] + b[1]))
    )
    final = {}
    for branch, count in per_branch.execute_and_collect():
        final[branch] = count  # a running count: the last value per branch is the total
    print(f"{len(records())} records, {sum(1 for r in records() if not r['message'].startswith('INFO'))} reached the agent")
    print(json.dumps(final))


if __name__ == "__main__":
    from flink_lessons.l10_datastream import main

    main()
