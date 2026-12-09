---
title: "Lesson 10: The agent inside a Flink job"
description: "Filter before the agent, aggregate after it: the cheapest model call is the one you don't make."
order: 10
---

# Lesson 10: The agent inside a Flink job

**Goal:** use plain Flink around the agent.
**File:** [`l10_datastream.py`](../python/src/flink_lessons/l10_datastream.py), and the
[windowed app](../python/src/log_triage/windowed_app/main.py)

## The idea

`from_datastream(stream, key_selector)` takes any DataStream and `to_datastream()` returns one.
Everything Flink does works on both sides: filters, joins with reference data, windows,
deduplication, sinks to any system. Flink Agents' main advantage over the other two frameworks
is here: **most events never need a model**, and Flink can drop, merge or summarise them first.

## The code

<!-- excerpt: ../python/src/flink_lessons/l10_datastream.py#main -->
```python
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
```

## Run it

```text
6 records, 5 reached the agent
{"ticket": 2, "page": 2, "human review": 1}
```

## Going further: windows

The [windowed app](../python/src/log_triage/windowed_app/main.py) groups each service's logs
into one-minute event-time windows, summarises each window (counts, most frequent error
templates), and sends only unusual windows to the agent. On `sample_burst.jsonl`, 96 records
became **one** model call ([production page 4](../../docs/production/04-time.md)).

## What can go wrong

- **Keys before and after the agent are independent.** The agent's key (`source`) partitions its
  memory; the `key_by` after it is a separate shuffle.
- **Event time needs watermarks.** The windowed app shows the PyFlink 2.3 trap:
  `with_idleness()` must be called before `with_timestamp_assigner()`, or the assigner is
  dropped and the job fails with `Record has Java Long.MIN_VALUE timestamp`.

## In the other frameworks

- **PydanticAI** and **LangGraph** have no stream operators: filtering and aggregating
  before the agent is your code or another system (a stream processor, a queue consumer).
  LangGraph's `Send` ([lesson 11](../../langgraph/docs/11-fan-out.md)) fans out inside one run.

**Next:** [Lesson 11: MCP](11-mcp.md)
