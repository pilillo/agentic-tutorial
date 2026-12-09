# Running agents in production: what the framework doesn't solve

[Agent architectures](architecture.md) covers where state lives and how each framework scales.
These pages cover what goes wrong once an agent runs unattended on real traffic. Most of it
applies to both projects in this repository. Each page says where stream agents
([flink-agents](../flink-agents/README.md)) and service agents
([pydantic-ai](../pydantic-ai/README.md)) differ, shows code for both, and ends
with a checklist.

The Flink Agents details are checked against the installed **0.4.0** package and the PydanticAI
details against **2.79**. Both APIs move quickly, so check them against your versions.

| # | Page | The short version |
|---|---|---|
| 1 | [Prompts, models and state change over time](production/01-change-and-replay.md) | Stamp every output with the model, prompt version and input id. Backfills cost tokens and give different answers: write them to a new topic. Memory has a schema: version it, set a TTL, upgrade through savepoints. |
| 2 | [Untrusted input with nobody watching](production/02-untrusted-input.md) | Anyone upstream writes to a stream agent's prompt. Decide in code first, delimit the data, constrain the output, let the model escalate but never suppress, keep stream tools read-only, and store facts in memory, not raw text. |
| 3 | [Slow models, timeouts and poison events](production/03-failures-and-backpressure.md) | Built-in actions turn model and tool errors into events; **your** actions must not raise, or one bad event stops every key. Dead-letter it instead. Throughput ≈ parallelism × calls in flight ÷ latency; durable execution and idempotency keys protect side effects. |
| 4 | [Time: event time vs processing time](production/04-time.md) | During lag or a backfill, "the last 5 minutes" means two different things. Key Kafka records, use event time, give the model explicit timestamps, do the arithmetic in code, and aggregate per window before the agent. |
| 5 | [Observability and cost](production/05-observability-and-cost.md) | Watch the pipeline, the agent's behaviour and its cost. Flink Agents reports tokens per model; add counters for labels and dead letters, but never put keys in metric names. Budget per key, with a rule-based fallback. |
| 6 | [Evaluating agents nobody talks to](production/06-evals.md) | A stream agent's mistakes are silent. Keep decisions in plain functions, evaluate them on real cases with the metric that matters (recall on alerts), shadow new versions on live traffic, review a sample daily, and join verdicts with later outcomes. |
| 7 | [Sharing tools between agents](production/07-shared-tools.md) | Put shared tools behind MCP servers, split read and write tools by server, give stream callers their own limits and short timeouts, make failed lookups explicit, and move lookups every run needs into the stream. |
| 8 | [Sandboxes for agents](production/08-sandboxes.md) | Model-written code never runs in the agent's process. Take away the network, the filesystem, credentials and unbounded resources; a fresh sandbox per call; stronger than a container (gVisor, microVM, hosted) for code from strangers. The sandbox sits behind a tool, so it works the same in every framework. |

## Every code example runs

The code on these pages is copied from the two projects, not written for the page. Each excerpt
is marked in the Markdown source with the file and the names it comes from, and
[sync_excerpts.py](sync_excerpts.py) copies the current code in. The test suites of both projects
fail if an excerpt and its source differ:

```bash
python3 docs/sync_excerpts.py           # refresh the excerpts after changing the code
python3 docs/sync_excerpts.py --check   # what the tests run
```

The results quoted on the pages (the prompt injection that `qwen3:1.7b` followed, the eval
scores, the windowed run) come from runs of the [Flink project](../flink-agents/README.md) on a
laptop CPU.
