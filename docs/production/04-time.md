# 4. Time: event time vs processing time

"Summarise the errors from this service in the last 5 minutes" has two meanings:

- the 5 minutes before **now**, on the wall clock: **processing time**
- the 5 minutes before **when the events happened**: **event time**

When the job keeps up, the two are close. During a backfill, after an outage, or when a
producer's buffered data arrives hours late, they're far apart, and an agent that confuses them
gives confident wrong answers.

**Back to:** [Running agents in production](../production-concerns.md)

---

## Where this example stands

The log-triage example has two shapes:

- **The per-record apps** (Python API, YAML, Java) read without watermarks: each record is
  triaged when it arrives. But every record carries its own `ts`
  ([types.py](../../flink-agents/python/src/log_triage/types.py)), and the agent reasons with it:
  the prompt shows the record's time, memory stores event times, and "alerts in the last 10
  minutes" is computed against the record's time, not the clock.
- **The windowed app** ([windowed_app/main.py](../../flink-agents/python/src/log_triage/windowed_app/main.py))
  uses event time with watermarks, and aggregates before the agent
  ([below](#aggregate-before-the-agent)).

[produce.sh](../../flink-agents/deploy/k8s/produce.sh) keys every Kafka record by its `source`.
Without a key, records from the same source land in different partitions, and Flink reads them in
no particular order relative to each other. Per-source ordering starts at the producer.

---

## What goes wrong for agents

| Situation | Processing-time agent | What it should do |
|---|---|---|
| **Catching up after 2 hours of lag** | sees 2 hours of errors arrive in 5 minutes: "error rate is 24× normal, alert" | compare against the events' own timestamps: the rate was normal |
| **Backfilling last week** | the prompt says "it is now 2026-12-08 14:05" for events from 2026-12-01 | give the model the event's time |
| **Memory written during a backfill** | "last seen 2 minutes ago" for an event from last week | store event timestamps in memory, not processing time |
| **Late events** | a 10-minute-old event is treated as current | decide explicitly: process with its real time, or drop |
| **Memory TTL** | expires on the wall clock. During a fast replay of a week of data, nothing expires, so memory spans the whole week | size memory by count as well as time (keep the last N) |

The last row is a Flink property: **state TTL is based on processing time.** The short-term
memory TTL ([page 1](01-change-and-replay.md#flink-agents)) can't express "forget events older
than 1 hour of event time". For that, store timestamps with entries and prune by event time in
your action.

---

## Give the model the right clock

Models are bad at time arithmetic and don't know the current time unless told. Both projects
should:

- **Put timestamps in the prompt.** Each record and each remembered entry carries its event time
  in ISO 8601 with a timezone.
- **State the reference time explicitly**: for a stream agent, the current **event's** time; for
  a chat agent, the real current time and the user's timezone.
- **Do the arithmetic in code.** Compute "3 errors in the last 10 minutes" in code and pass the
  result. Don't ask the model to count timestamps.

The example's history summary, which goes into the `<history>` section of the user message:

<!-- excerpt: ../../flink-agents/python/src/log_triage/triage_logic.py#event_time,summarise_history -->
```python
def event_time(ts: str | None) -> datetime:
    """The record's own timestamp (ISO 8601). Falls back to processing time without one."""
    if ts:
        parsed = datetime.fromisoformat(ts)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def summarise_history(history: dict, ts: str | None, minutes: int = 10) -> str:
    """Facts computed in code, so the model doesn't do time arithmetic (page 4)."""
    now = event_time(ts)
    start = now - timedelta(minutes=minutes)
    recent = [
        h for h in history["recent"] if h["ts"] and start <= datetime.fromisoformat(h["ts"]) <= now
    ]
    alerts = sum(1 for h in recent if h["label"] == "alert")
    last = history["recent"][-1] if history["recent"] else None
    lines = [f"Alerts from this source in the {minutes} minutes before this record: {alerts}"]
    if last:
        lines.append(f"Previous verdict for this source: {last['label']} at {last['ts']}")
    else:
        lines.append("No previous records from this source.")
    return "\n".join(lines)
```

For service agents the same applies with the real clock. In [lesson 9](../../pydantic-ai-tutorial/docs/09-extraction.md)
a small model turned "next Friday" into a Saturday and then a Monday, **even though it was given
today's date**. The fix there is the same: extract the phrase, convert it in code.

---

## Event time in Flink

To use event time, the job needs a timestamp per record and a **watermark**: Flink's estimate that
no events older than a given time are still to come.

1. A timestamp per record: `LogRecord.ts`, the time the log line was written.
2. A watermark strategy instead of `no_watermarks()`: "events can arrive up to 30 seconds out of
   order".
3. A decision about events later than that (below).

From the windowed app:

<!-- excerpt: ../../flink-agents/python/src/log_triage/windowed_app/main.py#RecordTime -->
```python
class RecordTime(TimestampAssigner):
    """Event time: when the log line was written, not when Flink reads it."""

    def extract_timestamp(self, value, record_timestamp) -> int:
        return int(logic.event_time(value.ts).timestamp() * 1000)
```

The strategy is built in `main()` (excerpted in full [below](#aggregate-before-the-agent)).
**The order of the calls matters in PyFlink 2.3:** `with_idleness()` after
`with_timestamp_assigner()` silently drops the assigner, and the window operator then fails with
`Record has Java Long.MIN_VALUE timestamp`. Call `with_idleness()` first.

**Watermarks and slow model calls.** The 0.4 agent operator holds back watermarks until the
records before them have finished their runs. Event time after the agent therefore moves only as
fast as the model calls complete. Downstream event-time windows wait for the slowest run in
progress. That's correct, but it means a stuck model call delays every event-time result
downstream: one more reason for timeouts ([page 3](03-failures-and-backpressure.md#timeouts)).

### Late events

With a 30-second bound, an event that arrives 10 minutes late is behind the watermark. Choose
explicitly:

| Policy | When |
|---|---|
| **Process it with its real timestamp** | the verdict is still useful (most triage) |
| **Route it to a late-events topic** | it would update a window that has already been reported |
| **Drop it, and count the drops** | only when the result is useless late, e.g. real-time alerting with a separate batch report |

---

## Aggregate before the agent

The most useful time-based pattern for stream agents: **don't call the agent per event, call it
per key per window.** The window summarises what happened; the agent interprets the summary.

```mermaid
flowchart LR
    K[(log-records)] --> W["key by source<br/>1-minute event-time window<br/>count, distinct error templates, examples"]
    W -->|only windows that look unusual| A[triage agent]
    A --> R[(triage-results)]
```

- 2,000 log lines per second from 200 sources becomes at most 200 agent runs per minute, and
  only the unusual ones reach the model.
- A hot key no longer limits throughput: the agent runs once per minute for it, whatever its
  volume ([page 3](03-failures-and-backpressure.md#what-sets-the-throughput)).
- The prompt contains facts computed in code (counts, new error types, first and last
  timestamps) plus a few example lines, instead of one raw line without context.

The window stage summarises in code ([windowing.py](../../flink-agents/python/src/log_triage/windowing.py))
and turns each unusual window into one record for the agent:

<!-- excerpt: ../../flink-agents/python/src/log_triage/windowing.py#MIN_ERRORS,summarise,looks_unusual,as_record -->
```python
MIN_ERRORS = 3  # a window with fewer errors than this (and nothing critical) is not sent


def summarise(source: str, start_ms: int, end_ms: int, records: list[LogRecord]) -> dict:
    errors = [r for r in records if r.message.startswith(ERROR_LEVELS) or logic.is_critical(r.message)]
    templates = Counter(template(r.message) for r in errors)
    return {
        "source": source,
        "window_start": datetime.fromtimestamp(start_ms / 1000, timezone.utc).isoformat(),
        "window_end": datetime.fromtimestamp(end_ms / 1000, timezone.utc).isoformat(),
        "records": len(records),
        "errors": len(errors),
        "critical": any(logic.is_critical(r.message) for r in records),
        "top_error_templates": templates.most_common(EXAMPLES),
        "examples": [r.message for r in errors[:EXAMPLES]],
    }


def looks_unusual(summary: dict) -> bool:
    return summary["critical"] or summary["errors"] >= MIN_ERRORS


def as_record(summary: dict) -> LogRecord:
    """The summary as the record the agent triages: facts computed in code, then examples."""
    lines = [
        f"WINDOW SUMMARY {summary['window_start']} to {summary['window_end']}: "
        f"{summary['records']} records, {summary['errors']} errors.",
        "Most frequent error templates: "
        + "; ".join(f"{count}x {tpl}" for tpl, count in summary["top_error_templates"]),
        "Examples:",
        *summary["examples"],
    ]
    return LogRecord(
        source=summary["source"],
        message="\n".join(lines),
        ts=summary["window_end"],
        id=f"{summary['source']}@{summary['window_start']}",
    )
```

The job wires it between the source and the same `LogTriageAgent` the per-record apps use:

<!-- excerpt: ../../flink-agents/python/src/log_triage/windowed_app/main.py#Summarise,main -->
```python
class Summarise(ProcessWindowFunction):
    def process(self, key, context, elements):
        window = context.window()
        yield windowing.summarise(key, window.start, window.end, list(elements))


def main() -> None:
    args = parse_args("Windowed log-triage agent")
    export_defaults()

    env = stream_env()
    add_connector_jars(env, args)
    agents_env = AgentsExecutionEnvironment.get_execution_environment(env)
    configure(agents_env)

    # Order matters in PyFlink 2.3: with_idleness() after with_timestamp_assigner() drops
    # the assigner, and the window then fails with "Record has Java Long.MIN_VALUE timestamp".
    watermarks = (
        WatermarkStrategy.for_bounded_out_of_orderness(Duration.of_seconds(30))
        .with_idleness(Duration.of_minutes(1))  # a quiet partition must not hold back time
        .with_timestamp_assigner(RecordTime())
    )
    window_records = (
        log_records(env, args)
        .assign_timestamps_and_watermarks(watermarks)
        .key_by(lambda r: r.source)
        .window(TumblingEventTimeWindows.of(Time.minutes(1)))
        .process(Summarise())
        .filter(windowing.looks_unusual)
        .map(windowing.as_record)
    )

    results = (
        agents_env.from_datastream(input=window_records, key_selector=lambda r: r.source)
        .apply(LogTriageAgent())
        .to_datastream()
    )
    write_results(results, args)
    agents_env.execute("log-triage (windowed)")
```

**A run** (`uv run python -m log_triage.windowed_app.main --input sample_burst.jsonl`):
[sample_burst.jsonl](../../flink-agents/python/sample_burst.jsonl) has 96 records from 3 sources
over 3 minutes, with a database outage in `orders` during the second minute. They became 9
windows, of which 1 was unusual, so **1 model call** instead of 96:

```json
{"kind": "result", "record_id": "orders@2026-12-08T09:01:00+00:00", "label": "alert",
 "decided_by": "model", "known_issue_status": "not_found", "incident_id": "INC-2c166466"}
```

The agent's short-term memory then holds per-source history at the right granularity: one entry
per unusual window, not one per log line.

---

## Service agents

For a chat or API agent, processing time is usually right: the user is asking about now. The
time problems there are different:

- **The model doesn't know today's date.** Put it in the instructions, with the user's timezone.
- **Stored conversations are resumed later.** "Tomorrow" in a message from last week means a
  specific date. Store timestamps with messages, and resolve relative dates when they're said.
- **Queued jobs run later than they were submitted.** A job from the worker queue
  ([worker pattern](../../pydantic-ai-tutorial/docs/architecture-patterns.md#2-the-decoupled-worker-pattern))
  should carry its submission time, and the agent should be told both times.

---

## Checklist

- [ ] Kafka records keyed by the entity whose order matters
- [ ] Records carry an event timestamp; the job uses event-time watermarks where the agent reasons over time
- [ ] The model gets explicit timestamps and a reference time; arithmetic happens in code
- [ ] Memory entries carry event timestamps; pruning by event time where it matters
- [ ] A policy for late events, and a count of them
- [ ] For high-volume keys: aggregate per window before the agent
