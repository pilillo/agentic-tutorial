# 3. Slow models, timeouts and poison events

A model call takes seconds and fails regularly: rate limits, timeouts, overloaded servers,
answers that don't parse. A stateless worker absorbs this with a queue that retries jobs. A
stream job has to handle it **inside** the pipeline, because one failure handled badly can stop
every key, not just the one that failed.

This page uses the behaviour of Flink Agents 0.4.0 as installed in
[flink-agents/python](../../flink-agents/python). Option names are from
`flink_agents.api.core_options.AgentExecutionOptions`.

**Back to:** [Running agents in production](../production-concerns.md)

---

## Where errors go

| Failure | What Flink Agents 0.4 does | What you must do |
|---|---|---|
| **Model call fails** (timeout, rate limit, server error) | the built-in chat action retries `max-retries` times (**default 0**), waiting `retry-wait-interval` seconds (default 1), doubled on each attempt. Then it emits a `ChatResponseEvent` with status `FAILED` instead of raising | set `max-retries`; handle `is_failed` in your response action |
| **A tool raises** | the exception is caught; the model receives the result ``Tool `name` execute failed.`` and the run continues | return explicit results for expected cases ("no known issue") instead of raising, so the model gets useful information |
| **Your own action raises** | the exception escapes the operator and **fails the job** | catch errors in every custom action |
| **The answer doesn't parse** | your code's problem | treat it as a failed run: dead-letter it |

The built-in actions are designed not to crash the job. The dangerous code is yours: the
`triage_log` and `emit_triage_result` actions. In this repository's scaffold they raise
`NotImplementedError`, which is exactly the failure described next.

---

## The poison event loop

An exception in a custom action fails the job. Flink's restart strategy restarts it from the last
checkpoint, which reads the same event again. The action fails again, and the job restarts again:

```mermaid
flowchart LR
    C[restore checkpoint] --> R[read events from checkpointed offset]
    R --> E[bad event for key A]
    E -->|action raises| F[job fails]
    F --> C
```

While this loops, **no key makes progress**: one malformed log line from one source stops triage
for every source. A stateless worker would fail one job and move on. Flink protects consistency
by stopping everything.

The fix is to never let an action raise for something about the event, and to route the event
somewhere a person can inspect it: a **dead-letter output**.

### A dead-letter pattern for Flink Agents

The agent has one output stream. Give every output a `kind`, and split the stream after the
agent: results go to `triage-results`, failures to `triage-dead-letter`.

```python
import traceback

from flink_agents.api.events.chat_event import ChatRequestEvent, ChatResponseEvent
from flink_agents.api.events.event import Event, OutputEvent
from flink_agents.api.runner_context import RunnerContext


def dead_letter(ctx: RunnerContext, stage: str, error: str, record: dict | None) -> None:
    ctx.send_event(OutputEvent(output={
        "kind": "dead_letter",
        "stage": stage,
        "error": error[:2000],
        "record": record,
    }))


def triage_log(event: Event, ctx: RunnerContext) -> None:
    try:
        record = event.input
        ctx.sensory_memory.set("record", {"source": record.source, "message": record.message})
        ctx.send_event(ChatRequestEvent(model="chat_model", messages=build_messages(record.message)))
    except Exception:
        dead_letter(ctx, "triage_log", traceback.format_exc(), None)


def emit_triage_result(event: Event, ctx: RunnerContext) -> None:
    record = ctx.sensory_memory.get("record")
    try:
        response = ChatResponseEvent.from_event(event)
        if response.is_failed:
            dead_letter(ctx, "model", response.error, record)
            return
        verdict = parse_verdict(response)  # raises on output that doesn't validate
        ctx.send_event(OutputEvent(output={"kind": "result", **verdict, "source": record["source"]}))
    except Exception:
        dead_letter(ctx, "emit_triage_result", traceback.format_exc(), record)
```

After the agent, split by `kind` with two filters on the output `DataStream`, each with its own
Kafka sink. Alert on the dead-letter rate.

Two cases still **should** stop the job:

- **Configuration errors** (wrong model name, missing credentials): every event would fail. A
  dead-letter topic full of copies of the same error is worse than a failed job that pages
  someone. Detect them at startup, or count consecutive failures and raise past a threshold.
- **Bugs in your own code** that affect every event: same reasoning.

Telling these apart from bad events is the main judgement call: **does it depend on the event?**
If yes, dead-letter it. If no, fail loudly.

### Stateless workers get this from the queue

A queue gives each job its own retry count: a failed job goes back to the queue, and after N
attempts it moves to the dead-letter queue. One bad job never blocks others
([worker pattern](../../pydantic-ai-tutorial/docs/architecture-patterns.md#2-the-decoupled-worker-pattern)).

---

## Retries: transient vs permanent

| Error | Type | Action |
|---|---|---|
| rate limit (429), timeout, 5xx, connection reset | transient | retry with backoff; Flink Agents: `max-retries`, `retry-wait-interval` |
| output doesn't match the schema | sometimes transient | one retry with the validation error in the prompt (PydanticAI does this: [lesson 5](../../pydantic-ai-tutorial/docs/05-retries-and-validation.md)); then dead-letter |
| malformed record, missing field | permanent | dead-letter immediately |
| content refused by the model | permanent for this prompt | dead-letter; review |
| authentication, unknown model | configuration | fail the job, alert |

```python
from flink_agents.api.core_options import AgentExecutionOptions

config = agents_env.get_config()
config.set(AgentExecutionOptions.MAX_RETRIES, 3)          # 4 attempts in total
config.set(AgentExecutionOptions.RETRY_WAIT_INTERVAL, 2)  # waits 2 s, 4 s, 8 s
```

Retries spend the same rate limit you're being limited by. Keep their number low, and rely on
backpressure (below) rather than aggressive retries to slow down.

---

## Backpressure: when the model can't keep up

Each Flink subtask can only work on a limited number of events at once. When those are all
waiting on the model, the subtask stops taking new events, its input buffers fill, and the
pressure travels upstream until the Kafka source reads more slowly. **Consumer lag** grows.

This is Flink working as designed: nothing is lost, events wait in Kafka. It becomes a problem
only when lag keeps growing for longer than your results can be late.

### What sets the throughput

```
events per second ≈ parallelism × events in flight per subtask ÷ seconds per event
```

The relevant Flink Agents 0.4 options:

| Option | Default | What it limits |
|---|---|---|
| `chat.async`, `tool-call.async` | `true` | model and tool calls run on a thread pool instead of blocking the subtask |
| `num-async-threads` | 2 × CPU cores | threads for those calls, per subtask |
| `max-in-flight-input-records` | 100 | input records being processed at once per subtask |
| `async.batch.timeout.ms` | `-1` (no timeout) | overall timeout per batch of async calls |

Example (illustrative): parallelism 4, 8 async threads per subtask, 3 seconds per model call:
4 × 8 ÷ 3 ≈ 10 model calls per second. If 1 event in 100 reaches the model, the job keeps up
with about 1,000 events per second. Beyond that, lag grows.

Note: concurrency comes from **different keys**. The 0.4 runtime queues a key's next record
while a run for that key is still in progress, so each key is processed one run at a time, in
order. That's what keeps short-term memory consistent, but a single busy key gets no faster with
more parallelism: at 3 seconds per run, one key handles at most one event every 3 seconds.
For keys that busy, aggregate before the agent: one run per key per window instead of one per
event ([page 4](04-time.md#aggregate-before-the-agent)).

### When lag keeps growing

In order of preference:

1. **Fewer model calls.** Filter, deduplicate and aggregate before the agent. This is almost
   always the biggest lever ([architecture, part 5](../architecture.md#5-scalability-what-actually-limits-you)).
2. **Faster calls.** A smaller model, shorter prompts, no thinking for easy cases, fewer tool
   round trips.
3. **More concurrency.** More async threads and higher parallelism, up to the provider's rate
   limit. Beyond that, more concurrency only creates more 429 errors.
4. **Degrade on purpose.** When lag passes a threshold, send only high-priority events to the
   model and handle the rest with rules, or batch them for later.

### Timeouts

Without a timeout, a stuck model request holds a thread forever, and enough stuck requests stall
the subtask. `async.batch.timeout.ms` is off by default, and its documentation in 0.4 warns that a
timed-out callback may keep running and occupy its worker. So:

- Set a timeout on the **client** in every model connection (for Ollama in Python,
  `request_timeout`; in Java, `requestTimeout`) and on every HTTP call your tools make.
- Set `async.batch.timeout.ms` as an outer limit.

---

## Side effects and recovery

After a failure, Flink restores the last checkpoint and replays events since then. Actions run
again for those events. Flink Agents limits the damage with **durable execution**:

- `ctx.durable_execute(func, *args)` stores the result of `func` in the action state store. When
  the same call is made again during recovery, it returns the stored result instead of calling
  `func`. The built-in chat action uses this for model calls.
- The action must be deterministic: same durable calls, same arguments, same order.
- This needs an action state store: `actionStateStoreBackend` set to Kafka or Fluss.

There's still a window: the call succeeded, but the job failed before the result was stored. For
that case, `durable_execute` accepts a **`reconciler`**: a function that, during recovery, asks
the outside system what happened ("does a ticket for this event id exist?") instead of calling
again.

```python
def open_ticket(event_id: str, summary: str) -> str:
    return tickets.create(idempotency_key=event_id, summary=summary)


def find_ticket(event_id: str):
    def reconcile() -> str:
        ticket = tickets.find_by_idempotency_key(event_id)
        if ticket is None:
            raise LookupError("not created")  # recovered as a failure
        return ticket.id
    return reconcile


ticket_id = ctx.durable_execute(
    open_ticket, event_id, summary,
    durable_id=f"ticket:{event_id}",
    reconciler=find_ticket(event_id),
)
```

The idempotency key does the real work: even if everything else goes wrong, the ticket system
creates one ticket per event. Use an id that comes from the record (the record's own id, or
Kafka topic, partition and offset), not one generated at processing time, which would differ on
the second run.

---

## Checklist

- [ ] Every custom action catches errors; nothing about an event can fail the job
- [ ] Failed model calls (`is_failed`) and unparseable answers go to a dead-letter topic
- [ ] Configuration errors fail fast, at startup if possible
- [ ] `max-retries` and `retry-wait-interval` set; retries are few
- [ ] Client timeouts on every model and tool call; `async.batch.timeout.ms` as an outer limit
- [ ] Throughput estimated (parallelism × in-flight ÷ latency) against expected volume
- [ ] Consumer lag monitored, with a plan for when it keeps growing
- [ ] Action state store configured; side-effect tools idempotent, with ids derived from the record
