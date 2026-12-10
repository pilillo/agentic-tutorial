# Observing an agent: traces, tokens and cost

You can't evaluate what you can't see. An agent's answer is the last step of a run that may
have called the model five times, run three tools, been sent back twice for a malformed reply,
and spent most of its tokens thinking. To judge the answer, and to find out why it went wrong,
you need the whole run. This chapter records it as a **trace** and reads it back. The
[next chapter](02-error-analysis.md) builds the evaluation on those traces.

The code is [PydanticAI lesson 18](../../pydantic-ai/lessons/l18_traces.py), on the on-call
assistant of [lesson 17](../../pydantic-ai/docs/17-oncall.md). The ideas carry over to the other
frameworks, as the section at the end shows.

**Where this fits:** this chapter records single runs in full, to evaluate them.
[Observability and cost](../production/05-observability-and-cost.md) is about watching a running
system, and [Flink Agents lesson 12](../../flink-agents/docs/12-observability.md) about the metrics and
trace log of a stream agent.

## What to capture

For each run:

| What | Why you need it | In the trace |
|---|---|---|
| the instructions and the input | the same question gets different answers under different instructions | `gen_ai.system_instructions`, `gen_ai.input.messages` |
| the model's reasoning | why it chose a tool, or skipped one | `thinking` parts of `gen_ai.output.messages` |
| every tool call, with arguments | what the agent looked at, and what it didn't | an `execute_tool` span: `gen_ai.tool.name`, `gen_ai.tool.call.arguments` |
| every tool result | what the agent saw: the answer is only as good as this | `gen_ai.tool.call.result` |
| retries, and why | a run that needed three tries is fragile, even if it ended well | the extra user turns in the message history |
| the final output | what the user got | `final_result` on the run's span |
| time per step | where a slow run spends its time | each span's start and end |
| tokens per model call | cost, and how fast the context grows | `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` |
| model, version, settings | to compare runs, and reproduce one | `gen_ai.request.model`, `gen_ai.response.model` |

## A standard: OpenTelemetry's GenAI conventions

[OpenTelemetry](https://opentelemetry.io) is the open standard for traces. Its
[semantic conventions for generative AI](https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-agent-spans/)
name the spans and attributes of an agent run:
- an `invoke_agent` span for the run
- a `chat <model>` span for each model call
- an `execute_tool <name>` span for each tool call
- `gen_ai.*` attributes for the content, tokens and finish reasons

Tools that understand the conventions can display any agent's runs the same way. Two things to
know as of December 2026:
- **They are still in Development status.** In June 2026 they moved out of the main
  conventions repository into their own,
  [semantic-conventions-genai](https://github.com/open-telemetry/semantic-conventions-genai),
  and attribute names can still change.
  ([Dash0's explainer](https://www.dash0.com/knowledge/opentelemetry-genai-semantic-conventions-explained),
  [Greptime](https://www.greptime.com/blogs/2026-05-09-opentelemetry-genai-semantic-conventions)).
- **PydanticAI already follows them.** Turn on instrumentation, and every agent run produces
  these spans.

## Collecting: spans to a file

The lesson sends the spans to a JSONL file, one span per line, so you can read and query them
without running any service. An OpenTelemetry *exporter* decides where spans go. This one writes
a line per span:

<!-- excerpt: ../../pydantic-ai/lessons/l18_traces.py#JsonlExporter,trace_to -->
```python
class JsonlExporter(SpanExporter):
    """Write each finished span as one JSON line. Attributes that hold JSON are parsed."""

    def __init__(self, path: Path):
        self.path = path

    def export(self, spans: list[ReadableSpan]) -> SpanExportResult:
        with self.path.open("a") as f:
            for span in spans:
                f.write(json.dumps(span_record(span)) + "\n")
        return SpanExportResult.SUCCESS


def trace_to(path: Path) -> None:
    """Send the spans of every agent run in this process to `path`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(JsonlExporter(path)))
    Agent.instrument_all(InstrumentationSettings(tracer_provider=provider))
```

`Agent.instrument_all` turns on instrumentation for every agent in the process. Instead of the
JSONL exporter, an OTLP exporter sends the same spans to Langfuse, Arize Phoenix, Logfire or any
OpenTelemetry backend. See [related work](03-related-work.md) for the options.

## Reading: from spans back to runs

A trace is a tree of spans sharing a trace id. The `invoke_agent` span carries the whole message
history and the final result. Its children carry each model call and tool call. The lesson folds
them back into one summary per run:

<!-- excerpt: ../../pydantic-ai/lessons/l18_traces.py#summarize,retry_kind -->
```python
def summarize(spans: list[dict]) -> RunSummary | None:
    root = next((s for s in spans if s["name"].startswith("invoke_agent")), None)
    if root is None:
        return None
    messages = root["attributes"].get("pydantic_ai.all_messages", [])
    # The run's question is its last user turn that isn't a retry: earlier turns are history.
    user_texts = [(i, p["content"]) for i, m in enumerate(messages) if m["role"] == "user"
                  for p in m["parts"] if p["type"] == "text"]
    start, question = next((i, t) for i, t in reversed(user_texts) if not is_retry(t))
    run = RunSummary(question=question, answer=root["attributes"].get("final_result"), seconds=root["seconds"])
    run.retries = [retry_kind(t) for i, t in user_texts if i > start and is_retry(t)]
    run.retries += [retry_kind(str(p["result"])) for m in messages[start:] for p in m["parts"]
                    if p["type"] == "tool_call_response" and p.get("name") == "final_result"
                    and p.get("result") != "Final result processed."]
    for span in sorted(spans, key=lambda s: s["start"]):
        a = span["attributes"]
        if a.get("gen_ai.operation.name") == "chat":
            run.model_calls += 1
            run.input_tokens += a.get("gen_ai.usage.input_tokens", 0)
            run.output_tokens += a.get("gen_ai.usage.output_tokens", 0)
            for message in a.get("gen_ai.output.messages", []):
                run.thinking += [p["content"] for p in message["parts"] if p["type"] == "thinking"]
        elif a.get("gen_ai.operation.name") == "execute_tool":
            name = a["gen_ai.tool.name"]
            result = a.get("gen_ai.tool.call.result", "")
            # The answer is a tool call too (final_result), or an output function: not a lookup.
            if name == "final_result" or str(a.get("logfire.msg", "")).startswith("running output function"):
                continue
            run.tool_calls.append((name, a.get("gen_ai.tool.call.arguments", {}), str(result)))
    return run


def retry_kind(text: str) -> str:
    """Why the agent had to ask again, from the feedback PydanticAI sent to the model."""
    if "<pyai:retry_feedback>" in text:  # an output validator raised ModelRetry
        feedback = text.split("<pyai:retry_feedback>")[1].split("</pyai:retry_feedback>")[0]
        return f"validator: {' '.join(feedback.split())[:60]}"
    if "json_invalid" in text:
        return "reply was not the answer's JSON"
    if "Please return text or include" in text:
        return "empty reply"
    if "'type'" in text or '"type"' in text:
        return "answer failed the schema"
    return f"validator: {' '.join(text.split())[:60]}"
```

**Retries come in four kinds.** PydanticAI asks the model again in four situations, and the
traces of this book's runs show all four:
- the model answered in plain text instead of calling the answer tool
- it returned nothing but thinking
- its answer failed the schema
- an output validator rejected it

Counting them by kind shows which one a fix should target.

**Cost.** Tokens times price gives the cost. The local model costs only time, so the lesson also
prices the same tokens on a hosted model, using the price data in
[`genai-prices`](https://github.com/pydantic/genai-prices) (a dependency of PydanticAI).

## Run it

```bash
cd pydantic-ai
MODEL=ollama:qwen3:1.7b uv run python -m lessons.l18_traces
```

Real output (a GTX 1080 running Ollama; the four questions of lesson 17 in one conversation):

```text
model: ollama:qwen3:1.7b, spans -> out/l18_traces.jsonl

15 spans: chat qwen3:1.7b, execute_tool get_incident, invoke_agent agent

question                                         calls tools retries  tokens in/out  seconds $ claude-haiku-5-5
What happened on orders this morning?                4     1       2    4058/1548       32.4            0.00118
Was anything done about the database one, and wh     2     0       1    1292/583        10.7            0.00042
Is the payments incident just a known test we ca     2     0       1    2035/659        12.6            0.00053
What's the status of INC-0badc0de?                   2     0       1    2900/545        11.1            0.00056
total                                               10     1       5   10285/3335       66.8            0.00270

question: Was anything done about the database one, and who approved it?
  thinking 1: Okay, let's see. The user is asking if anything was done about the database one and who approved it. First, I need to figure out which incident they're referring to. The incident IDs provided are INC-67985d22, INC-5bac1d21, and INC-5fcf7015. The user mentioned "database one," but looking at the inci...
  thinking 2: Okay, the user asked if anything was done about the database incident and who approved it. My initial response said nothing was done and there's no approval, but the system said it failed validation because the response wasn't valid JSON. Wait, the error message shows the input is a string, not JSON...
  retry: reply was not the answer's JSON
  answer: {'answer': 'Nothing was done regarding the database incident, and no approval record is available. The records do not contain any incident related to this issue.', 'incident_ids': [], 'records_cover_it': False}
```

## What the traces show

Four questions, and the traces already say a lot that the answers alone don't:

- **Every run needed a retry.** Five retries in four runs, all of the same kind: the model
  answered in plain text where PydanticAI expected the answer's structure. The users saw
  answers. Only the trace shows that each one took two or more model calls, and that the next
  failure would end in no answer at all. The [next chapter](02-error-analysis.md) finds that
  this happens to almost half the questions.
- **The thinking explains a wrong answer.** "The user mentioned 'database one', but looking at
  the incidents…": the model only saw the one-line index (incident id, service, status). It
  never linked "the database one" to the postgres outage. It called no tool, and answered that
  nothing was done. The trace shows *why*, which tells you what to fix: the lookup, not the
  wording.
- **One tool call in four runs.** The instructions say to call `get_incident` for any incident
  the answer talks about. The tool column shows how often that happened.
- **Cost is mostly input.** 10,285 input tokens against 3,335 output: every model call resends
  the instructions, the incident index, the history and the tool results. On Claude Haiku 5.5
  the four answers would cost about a quarter of a cent; on the local model, 67 seconds of a
  GPU.
- **Times vary with the machine and its load.** The same four questions took 38 seconds in an
  earlier run, when the model had the GPU to itself.

## Content is data: handle it like data

A trace holds everything the agent saw: questions, log lines, tool results, the model's
reasoning. In production that includes customer data and secrets that leaked into logs. Treat
the trace store like a database of user data:
- decide what to record: PydanticAI's `InstrumentationSettings(include_content=False)` keeps the
  structure and drops the text
- redact before export
- set a retention period
- limit who can read it

The [production chapter on observability](../production/05-observability-and-cost.md) covers
metrics, cost caps, and following one event through a stream.

## In the other frameworks

- **LangGraph.** LangChain's callback system reports every node, model call and tool call. The
  LangSmith and Langfuse integrations build their traces on it. Without a service:
  - `stream_mode="updates"` shows each step as it runs ([LangGraph lesson 13](../../langgraph/docs/13-streaming.md))
  - the checkpoint history keeps every state of a thread ([lesson 8](../../langgraph/docs/08-time-travel.md))

  A checkpoint is a trace you can resume from, which none of the other two has.
- **Flink Agents.** A run is an event chain inside a Flink job. Flink Agents 0.4 has no GenAI
  spans. It has:
  - the **trace log**: every event with the action that produced it ([Flink lesson 12](../../flink-agents/docs/12-observability.md))
  - Flink's metrics system, for counts and latencies across the stream

  To evaluate a streaming agent, sample its outputs together with their inputs, as
  [Evaluating agents nobody talks to](../production/06-evals.md) describes.
