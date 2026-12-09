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
`triage_log` and `emit_triage_result` actions. An earlier version of this repository's example
raised `NotImplementedError` in both: exactly the failure described next.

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
agent: results go to `triage-results`, failures to `triage-dead-letter`. The two actions of the
example, which every app (Python API, YAML) runs:

<!-- excerpt: ../../flink-agents/python/src/log_triage/actions.py#_dead_letter,triage_log,emit_triage_result -->
```python
def _dead_letter(ctx: RunnerContext, stage: str, error: str, record: dict | None) -> None:
    _count(ctx, "deadLetters")
    ctx.send_event(OutputEvent(output=logic.dead_letter_record(stage, error, record)))


def triage_log(event: Event, ctx: RunnerContext) -> None:
    """Trigger: input. Decide in code when possible, otherwise ask the model."""
    record = None
    try:
        # The input crosses the JVM boundary and may arrive as a dict: validate it.
        log = LogRecord.model_validate(InputEvent.from_event(event).input)
        record = {
            "id": logic.record_id(log.source, log.message, log.ts, log.id),
            "source": log.source,
            "message": log.message,
            "ts": logic.event_time(log.ts).isoformat(),
        }
        ctx.sensory_memory.set("record", record)  # cleared when the run ends

        if logic.is_critical(log.message):
            verdict = logic.rule_based_verdict(log.message, "critical marker in the record")
            _finish(ctx, record, logic.result_record(record, verdict, "alert", "rule"))
            return

        day = record["ts"][:10]
        if not logic.within_budget(ctx.short_term_memory.get("budget"), day):
            verdict = logic.rule_based_verdict(log.message, "daily token budget for this source spent")
            _finish(ctx, record, logic.result_record(record, verdict, verdict.label, "budget"))
            return

        history = logic.load_history(ctx.short_term_memory.get("history"))
        user_text = logic.build_user_message(
            log.source, log.message, record["ts"], logic.summarise_history(history, record["ts"])
        )
        ctx.send_event(
            ChatRequestEvent(
                model=CHAT_MODEL,
                messages=[ChatMessage.user(user_text)],
                output_schema=OutputSchema(output_schema=logic.Verdict),
            )
        )
    except Exception:
        _dead_letter(ctx, "triage_log", traceback.format_exc(), record)


def emit_triage_result(event: Event, ctx: RunnerContext) -> None:
    """Trigger: chat_response. Validate the answer, apply the rules, emit the result."""
    record = ctx.sensory_memory.get("record")
    try:
        response = ChatResponseEvent.from_event(event)
        if response.is_failed:
            _dead_letter(ctx, "model", response.error, record)
            return
        result = response.response
        try:
            verdict = logic.parse_verdict(response.structured_output, result.text)
        except ValueError as error:
            _count(ctx, "parseFailures")
            _dead_letter(ctx, "parse", str(error), record)
            return

        usage = result.usage
        input_tokens = usage.prompt_tokens if usage else None
        output_tokens = usage.completion_tokens if usage else None
        day = record["ts"][:10]
        ctx.short_term_memory.set(
            "budget",
            logic.spend(ctx.short_term_memory.get("budget"), day, (input_tokens or 0) + (output_tokens or 0)),
        )
        label = logic.final_label(record["message"], verdict)
        _finish(
            ctx,
            record,
            logic.result_record(
                record, verdict, label, "model", result.model, input_tokens, output_tokens
            ),
        )
    except Exception:
        _dead_letter(ctx, "emit_triage_result", traceback.format_exc(), record)
```

After the agent, the stream is split by `kind` with two filters, each with its own Kafka sink:

<!-- excerpt: ../../flink-agents/python/src/log_triage/runtime.py#write_results -->
```python
def write_results(results: DataStream, args: argparse.Namespace) -> None:
    """Print the outputs, or split them by kind into the results and dead-letter topics.

    Every output is a dict with ``kind`` = ``result`` or ``dead_letter``
    (see log_triage.triage_logic).
    """
    def to_json(stream: DataStream) -> DataStream:
        return stream.map(lambda r: json.dumps(r, default=str), output_type=Types.STRING())

    if not args.kafka_bootstrap:
        to_json(results).print()
        return
    to_json(results.filter(lambda r: r.get("kind") == "result")).sink_to(
        _kafka_sink(args.kafka_bootstrap, args.output_topic)
    )
    to_json(results.filter(lambda r: r.get("kind") == "dead_letter")).sink_to(
        _kafka_sink(args.kafka_bootstrap, args.dead_letter_topic)
    )
```

This pattern caught a real bug while the example was being written: the input arrived in the
action as a `dict`, not as the `LogRecord` object the code expected. Every record became a
`dead_letter` output with the traceback, and the job kept running, instead of entering the
restart loop. The fix is the `LogRecord.model_validate(...)` line above.

Alert on the dead-letter rate.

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

The example sets 2 retries with a 1-second base wait (`configure` in
[config.py](../../flink-agents/python/src/log_triage/config.py), excerpted on
[page 1](01-change-and-replay.md#flink-agents)): 3 attempts, waiting 1 s, then 2 s.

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
- This needs an action state store: `actionStateStoreBackend` set to `kafka` or `fluss`. Without
  one there is nothing to replay from. The example enables a Kafka store when
  `ACTION_STATE_KAFKA_BOOTSTRAP` is set, as its Kubernetes manifests do (`configure`, excerpted
  on [page 1](01-change-and-replay.md#flink-agents)).

There's still a window: the call succeeded, but the job failed before the result was stored. For
that case, `durable_execute` accepts a **`reconciler`**: a function that, during recovery, asks
the outside system what happened ("does an incident for this record exist?") instead of calling
again.

The example opens an incident for every alert without a known issue. The incident store
(a file here; your incident system in production) creates at most one incident per idempotency
key:

<!-- excerpt: ../../flink-agents/python/src/log_triage/backends.py#open_incident,incident_reconciler -->
```python
def open_incident(idempotency_key: str, source: str, summary: str) -> str:
    """Create an incident, or return the existing one for this idempotency key."""
    INCIDENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with INCIDENTS_FILE.open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        existing = find_incident(idempotency_key)
        if existing is not None:
            return existing
        incident = {
            "id": f"INC-{uuid.uuid4().hex[:8]}",
            "idempotency_key": idempotency_key,
            "source": source,
            "summary": summary[:300],
        }
        handle.write(json.dumps(incident) + "\n")
        return incident["id"]


def incident_reconciler(idempotency_key: str):
    """For durable execution: after a crash, ask the store what happened instead of
    calling again (page 3)."""

    def reconcile() -> str:
        existing = find_incident(idempotency_key)
        if existing is None:
            raise LookupError(f"no incident for {idempotency_key}")
        return existing

    return reconcile
```

The action calls it through durable execution, with the record's id as both the durable id and
the idempotency key:

<!-- excerpt: ../../flink-agents/python/src/log_triage/actions.py#_finish -->
```python
def _finish(ctx: RunnerContext, record: dict, result: dict) -> None:
    """Write the derived fact to memory, open an incident for alerts, emit the result."""
    history = logic.load_history(ctx.short_term_memory.get("history"))
    ctx.short_term_memory.set(
        "history", logic.remember(history, record["ts"], result["label"], result["known_issue_id"])
    )
    if result["label"] == "alert" and result["known_issue_id"] is None:
        # Durable: after a recovery the stored result is returned instead of calling
        # again; the reconciler covers a crash between the call and storing its result.
        result["incident_id"] = ctx.durable_execute(
            backends.open_incident,
            record["id"],
            record["source"],
            record["message"],
            durable_id=f"incident:{record['id']}",
            reconciler=backends.incident_reconciler(record["id"]),
        )
    _count(ctx, f"label_{result['label']}")
    ctx.send_event(OutputEvent(output=result))
```

The idempotency key does the real work: even if everything else goes wrong, the incident store
creates one incident per record.

**What the Kubernetes runs showed.** While testing the deployment, the in-cluster Ollama got stuck
(a CPU-starved node). Model calls timed out, were retried twice with backoff, and then became
dead letters, while the job kept running:

```json
{"kind": "dead_letter", "stage": "model", "record": {"id": "r4", ...}, "error": "ReadTimeout: timed out"}
```

The job was then redeployed from scratch twice, each time re-reading the topic from the start: r3
was processed three times and r6 twice. Each still has exactly one incident (`INC-fd7522e7`,
`INC-fcc4b4cc`), because the incident store, on the shared volume, is keyed by record id. The
duplicate *results* in `triage-results` are the price of reprocessing: consumers of the topic must
deduplicate by `record_id` too. Use an id that comes from the record (the record's own id, or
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
