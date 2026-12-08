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

The log-triage scaffold uses **processing time only**. The sources are built with
`WatermarkStrategy.no_watermarks()` ([runtime.py](../../flink-agents/python/src/log_triage/runtime.py)),
and `LogRecord` has no timestamp ([types.py](../../flink-agents/python/src/log_triage/types.py)).
That's fine while each record is triaged on its own. It stops being fine as soon as the agent
reasons about history ("this source has failed 3 times recently") or the job is replayed.

Also: [produce.sh](../../flink-agents/deploy/k8s/produce.sh) sends records **without a Kafka
key**. Records from the same source can land in different partitions, and Flink then reads them
in no particular order relative to each other. Per-source ordering starts at the producer: key
the Kafka record by `source`.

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

```python
from datetime import datetime, timedelta


def recent_context(history: list[dict], event_time: datetime) -> str:
    window_start = event_time - timedelta(minutes=10)
    recent = [h for h in history if datetime.fromisoformat(h["ts"]) >= window_start]
    errors = sum(1 for h in recent if h["label"] == "alert")
    return (
        f"Time of this record: {event_time.isoformat()}\n"
        f"Alerts from this source in the 10 minutes before it: {errors}"
    )
```

For service agents the same applies with the real clock. In [lesson 9](../../pydantic-ai-tutorial/docs/09-extraction.md)
a small model turned "next Friday" into a Saturday and then a Monday, **even though it was given
today's date**. The fix there is the same: extract the phrase, convert it in code.

---

## Event time in Flink

To use event time, the job needs a timestamp per record and a **watermark**: Flink's estimate that
no events older than a given time are still to come.

1. Add a timestamp to `LogRecord` (the time the log line was written).
2. Replace `no_watermarks()` with a bounded-out-of-orderness strategy: "events can arrive up to
   30 seconds out of order".
3. Decide what happens to events later than that (below).

A sketch with PyFlink 2.3 (check the types against your version):

```python
from pyflink.common import Duration, WatermarkStrategy
from pyflink.common.watermark_strategy import TimestampAssigner


class RecordTime(TimestampAssigner):
    def extract_timestamp(self, value, record_timestamp) -> int:
        return parse_epoch_millis(value)  # from the record's own timestamp field


strategy = (
    WatermarkStrategy.for_bounded_out_of_orderness(Duration.of_seconds(30))
    .with_timestamp_assigner(RecordTime())
    .with_idleness(Duration.of_minutes(1))  # a quiet partition shouldn't hold back time
)
```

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

A sketch of the window stage in PyFlink (the aggregation itself is ordinary Flink code):

```python
from pyflink.common.time import Time
from pyflink.datastream.window import TumblingEventTimeWindows

summaries = (
    records
    .key_by(lambda r: r.source)
    .window(TumblingEventTimeWindows.of(Time.minutes(1)))
    .process(SummariseWindow())  # count, distinct templates, a few example lines
    .filter(looks_unusual)       # rules: new template, error rate above baseline
)
# summaries, not raw records, are what the agent reads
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
