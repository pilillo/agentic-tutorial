# 5. Observability and cost

A web service that fails returns errors. An agent that fails often keeps returning
well-formed answers that are wrong, slow or expensive. You need to see three things: whether the
pipeline is healthy, whether the agent behaves, and what it costs.

**Back to:** [Running agents in production](../production-concerns.md)

**Where this fits:** this page is about watching a running system: the pipeline's health, the
agent's behaviour and its cost, for both kinds of agent.
[Observing an agent](../evaluation/01-observability.md) records single runs in full, as the input to
an evaluation, and [Flink Agents lesson 12](../../flink-agents/docs/12-observability.md) shows the
metrics and trace log Flink Agents provides.

---

## Three layers to watch

| Layer | Question | Stream agent (Flink) | Service agent |
|---|---|---|---|
| **Pipeline** | is work flowing? | consumer lag, backpressure, checkpoint duration and failures, job restarts | request rate, latency, error rate, queue depth |
| **Agent behaviour** | are the answers plausible? | label distribution, dead-letter rate, parse failures, tool errors, retries | the same, plus user feedback |
| **Cost** | what does it cost, and who causes it? | tokens per model, per agent version, per key or tenant | tokens per user, per feature |

The pipeline layer is ordinary Flink or service monitoring. The other two are specific to agents
and are what this page covers.

---

## What you get, and what you add

### Flink Agents 0.4

**Built in:**

| What | Where |
|---|---|
| prompt and completion tokens, per model | counters `promptTokens`, `completionTokens` in a `model` sub-group of the action's metric group |
| retries of model calls | counters `retryCount`, `retryWaitSec` per model resource |
| a trace of events per run | the **trace log**: `trace-log.output-type` (`slf4j` by default, or `file` with `trace-log.base-dir`); events at `STANDARD` level by default, strings truncated to 2,000 characters |
| memory reads and writes as events | `memory.generate-event` options, off by default |

These are reported through Flink's metric system, so they reach whatever reporter the cluster
uses (Prometheus, JMX, …).

**Add yourself**, through `ctx.action_metric_group` in your actions. The example counts
`deadLetters`, `parseFailures` and `label_alert` / `label_noise` (a fixed, small set of names)
with one helper:

<!-- excerpt: ../../flink-agents/python/src/log_triage/actions.py#_count -->
```python
def _count(ctx: RunnerContext, name: str) -> None:
    group = ctx.action_metric_group
    if group is not None:  # None when not running on Flink
        group.get_counter(name).inc()
```

### PydanticAI

PydanticAI emits **OpenTelemetry** spans for each run, model request and tool call, with token
counts. Send them to Logfire (`logfire.instrument_pydantic_ai()`) or any OpenTelemetry backend.
Per-run usage is in `result.usage`, and `UsageLimits` stops a run that goes over a limit
([lesson 7](../../pydantic-ai/docs/07-multi-agent.md)).

---

## Don't put keys in metric names

Metrics are for a **small, fixed set of labels**: model, agent version, label, outcome. A metric
per source, user or tenant creates thousands of time series, slows down the metrics system and
usually breaks it.

For per-key questions ("which source costs the most?"), put the numbers in the **output
records** ([page 1](01-change-and-replay.md#stamp-every-output): tokens, model, key) and
aggregate them where you aggregate data: Flink SQL, a warehouse, or a dashboard on the results
topic.

| Question | Use |
|---|---|
| total tokens per model per minute | metrics |
| dead-letter rate | metrics |
| label distribution across all keys | metrics |
| tokens per source today | output records, aggregated |
| which sources' label mix changed this week | output records, aggregated |
| why this one event was labelled `noise` | the trace log and the stored output record |

---

## Following one event

When someone asks "why was this alert classified as noise?", you need the whole path of that
event: the input, what memory contained, what the model was sent, what it answered, which tools
ran, what was emitted.

- **One id for the whole path.** Use the record's own id (or Kafka topic, partition and offset).
  Put it in sensory memory at the start of the run, in every output and dead-letter record, and in
  any log line you write.
- **The trace log has the detail.** It records the run's events, including model requests and
  responses, truncated. Keep it long enough for investigations, and no longer: it contains the
  event content.
- **Store what the model saw** for a sample of runs, or all runs if volume allows: the final
  messages, the memory used and the raw answer. This is also your evaluation dataset
  ([page 6](06-evals.md)).

**Personal data.** Trace logs, stored prompts, dead-letter topics, checkpoints and short-term
memory all contain event content. Each needs a retention period, and access control that matches
the data in it.

---

## Cost

### Where the money goes

```
cost ≈ events × fraction sent to the model × model calls per run × tokens per call × price per token
```

Tool round trips multiply calls per run; long memory multiplies tokens per call. The levers, most
effective first:

| Lever | Typical effect | How |
|---|---|---|
| **Send fewer events to the model** | 10× to 1000× | rules, deduplication, windowed aggregation ([page 4](04-time.md#aggregate-before-the-agent)) |
| **A smaller model for most cases** | 5× to 50× per call | a cascade: the small model first, the large one for uncertain cases ([patterns](../architecture.md#6-typical-patterns)) |
| **Shorter prompts** | proportional | bounded memory, summaries instead of raw history ([lesson 13](../../pydantic-ai/docs/13-short-term-memory.md)) |
| **Fewer tool round trips** | proportional | precompute context in the stream instead of looking it up through tools |
| **Prompt caching** | large discount on repeated prefixes | a stable system prompt first, variable content last |
| **Batch APIs** | about half price, results later | for backfills and non-urgent work |

### Cap the spend

Rate limits protect the provider; budgets protect you. A stuck upstream system that repeats the
same error 10,000 times should not cost 10,000 model calls.

**Per key, in the stream.** Keep a small budget counter in short-term memory and fall back to
rules when it's spent. The example's budget functions are pure; the actions read and write the
counter:

<!-- excerpt: ../../flink-agents/python/src/log_triage/triage_logic.py#DAILY_TOKEN_BUDGET,within_budget,spend -->
```python
DAILY_TOKEN_BUDGET = 50_000


def within_budget(budget: dict | None, day: str, limit: int = DAILY_TOKEN_BUDGET) -> bool:
    budget = budget or {}
    return budget.get("day") != day or budget.get("tokens", 0) < limit


def spend(budget: dict | None, day: str, tokens: int) -> dict:
    budget = dict(budget or {})
    if budget.get("day") != day:
        budget = {"day": day, "tokens": 0}
    budget["tokens"] += tokens
    return budget
```

The input action checks `within_budget` before sending the chat request; if it's spent, it emits
a rule-based verdict with `decided_by: "budget"`. The result action calls `spend` with the tokens
from `ChatResult.usage`. `day` is the record's date, not today's ([page 4](04-time.md)), so a
backfill is budgeted by the days it covers. Both actions are excerpted on
[page 3](03-failures-and-backpressure.md#a-dead-letter-pattern-for-flink-agents).

**Per user or tenant, in a service.** The same counter, in the database or a cache, checked
before `agent.run`. `UsageLimits` caps a single run; it doesn't know about yesterday.

**Globally.** A provider-side spending limit, and an alert on the token metrics well below it.

---

## Checklist

- [ ] Dashboards for the three layers: pipeline, behaviour, cost
- [ ] Token metrics per model reported (built in for Flink Agents; OpenTelemetry for PydanticAI)
- [ ] Custom counters for dead letters, parse failures and labels; no per-key metric names
- [ ] Tokens, model and key stored in every output record, aggregated for per-key cost
- [ ] One id followed through inputs, outputs, dead letters and logs
- [ ] Retention and access rules for trace logs, stored prompts, dead letters and checkpoints
- [ ] Budgets per key or tenant, with a rule-based fallback; a global spending limit
