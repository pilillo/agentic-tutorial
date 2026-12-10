---
title: "Lesson 12: Observability"
description: "Action metrics, and the trace log: every event of every run, linked to the action that sent it."
order: 12
---

# Lesson 12: Observability

**Goal:** see what each run did, after the fact.
**File:** [`l12_observability.py`](../python/src/flink_lessons/l12_observability.py)

**Where this fits:** this lesson is the Flink Agents side: its action metrics and trace log.
[Observability and cost](../../docs/production/05-observability-and-cost.md) covers what to watch in
a running pipeline, and [Observing an agent](../../docs/evaluation/01-observability.md) records a
PydanticAI run as an OpenTelemetry trace.

## The idea

- **Metrics.** `ctx.action_metric_group` (per action) and `ctx.agent_metric_group` (per agent)
  return Flink metric groups: counters, meters, gauges, histograms. They're exported like any
  Flink metric, by the cluster's reporters (Prometheus, JMX, OpenTelemetry…), next to the
  built-in ones (records in and out, backpressure, checkpoint times). Outside a job they are
  `None`.
- **Trace log.** Flink Agents writes every event of every run as a JSON line: run id, key,
  agent, event type, the id of the event that caused it and the action that sent it, and the
  event's attributes. From it you can rebuild any run.

## The code

<!-- excerpt: ../python/src/flink_lessons/l12_observability.py#MeteredAgent,run_chains -->
```python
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
```

## Run it

```text
--- job finished: 6 inputs, 6 outputs, 8s
trace log, one chain per run:
   payments-api run 6e068b64: _input_event (from -) -> _output_event (from classify)
   search run fdb5a5f2: _input_event (from -) -> _output_event (from classify)
   orders run 277b1e69: _input_event (from -) -> _output_event (from classify)
   (6 runs in the trace log, 10s)
```

With a model, the chain shows the built-in actions too. Lesson 4's debugging used it: the
trace log held the tool calls, their arguments, and the
`INVALID_ARGUMENT /: additionalProperties` errors that the model never saw.

## What can go wrong

- **The metrics weren't exported here.** The local MiniCluster logged "No metrics reporter
  configured" even with the SLF4J reporter set in a `config.yaml`: it doesn't load the reporter
  plugins that PyFlink ships in `plugins/`. The counters are registered (the job runs without
  error), but seeing them needs a real cluster with a reporter configured. That part wasn't
  verified in this tutorial.
- **The trace log grows across jobs.** It's appended to by every job that writes to the same log
  directory; the lesson deletes it first. In production, ship it to your log pipeline and set
  limits (`trace-log.standard.max-string-length` and related options).
- **The trace log holds prompts, answers and records**: personal data in your logs. The plain
  Flink log is worse: during this tutorial a Beam cleanup warning in the local Flink log
  contained the **whole process environment**, API keys included. Treat Flink logs as secrets.

## In the other frameworks

- **PydanticAI**: OpenTelemetry spans per run, model call and tool call
  (`logfire.instrument_pydantic_ai()`), [production page 5](../../docs/production/05-observability-and-cost.md).
- **LangGraph** ([lesson 13](../../langgraph/docs/13-streaming.md)): stream modes while
  running, and the checkpoint history afterwards ([lesson 8](../../langgraph/docs/08-time-travel.md)).

**Next:** [Lesson 13: Testing](13-testing.md)
