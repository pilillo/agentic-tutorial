"""Lesson 12: observability. Metrics from actions, and the trace log of every run.

- Metrics: `ctx.action_metric_group` (per action) and `ctx.agent_metric_group` (per agent)
  give Flink counters, meters, gauges and histograms. They go wherever the cluster's metric
  reporters send Flink metrics (Prometheus, JMX, ...). The local MiniCluster used here loads
  no reporter plugin, so they're registered but not exported: see the guide.
- Trace log: Flink Agents writes every event of every run as a JSON line, with the run id,
  the key, and the action that sent it. The lesson rebuilds each run's chain from it.

Run:  uv run python -m flink_lessons.l12_observability
"""

import json
import sysconfig
import time
from collections import defaultdict
from pathlib import Path

from flink_agents.api.agents.agent import Agent
from flink_agents.api.decorators import action
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.runner_context import RunnerContext

from flink_lessons.common import records, run

PYFLINK = Path(sysconfig.get_paths()["purelib"]) / "pyflink"
LOG_DIR = PYFLINK / "log"


class MeteredAgent(Agent):
    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def classify(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input
        level = record["message"].split(" ", 1)[0]
        metrics = ctx.action_metric_group
        if metrics is not None:  # None outside a Flink job (e.g. in unit tests)
            metrics.get_counter(f"records_{level}").inc()
            metrics.get_histogram("message_length").update(len(record["message"]))
        ctx.send_event(OutputEvent(output={"id": record["id"], "level": level}))


def run_chains() -> dict[str, list[str]]:
    trace = next(LOG_DIR.glob("*.trace-log.log"))
    chains: dict[str, list[str]] = defaultdict(list)
    for line in trace.read_text().splitlines():
        entry = json.loads(line[line.index("{"):])
        upstream = entry["entityMetadata"].get("upstreamActionName") or "-"
        chains[f"{entry['businessKey']} run {entry['inputRunId'][:8]}"].append(f"{entry['entityName']} (from {upstream})")
    return chains


def main() -> None:
    for trace in LOG_DIR.glob("*.trace-log.log"):
        trace.unlink()  # the trace log is appended to by every job: start clean
    started = time.time()
    run(MeteredAgent(), records())
    print("\ntrace log, one chain per run:")
    for run_id, chain in list(run_chains().items())[:3]:
        print(f"   {run_id}: {' -> '.join(chain)}")
    print(f"   ({len(run_chains())} runs in the trace log, {time.time() - started:.0f}s)")


if __name__ == "__main__":
    from flink_lessons.l12_observability import main

    main()
