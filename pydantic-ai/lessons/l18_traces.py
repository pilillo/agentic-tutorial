"""Lesson 18: observing an agent. Every run becomes an OpenTelemetry trace in a local file.

PydanticAI emits OpenTelemetry spans that follow the GenAI semantic conventions: one
`invoke_agent` span per run, a `chat <model>` span per model call (instructions, messages,
the model's thinking, tokens, finish reason), and an `execute_tool <name>` span per tool call
(arguments and result). Here they go to a JSONL file, one span per line, so you can read and
analyse them without any service. The same spans can go to Langfuse, Arize Phoenix, Logfire
or any OTLP backend by swapping the exporter (see the guide).

The agent is the on-call assistant of lesson 17. Then this lesson turns each run's spans into
a summary: the question, the answer, the tool calls, the reasoning, and the cost in time,
tokens and money.

Run:  uv run python -m lessons.l18_traces
"""

import asyncio
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from genai_prices import Usage, calc_price
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from pydantic_ai import Agent, InstrumentationSettings

from lessons.common import get_model_name
from lessons.l17_oncall import QUESTIONS, SAMPLES, OnCallDeps, chat, load_incidents

OUT = Path(__file__).resolve().parents[1] / "out"
HOSTED_MODEL = "claude-haiku-5-5"  # what the same tokens would cost on a hosted model


# --- Collecting: spans to a JSONL file -------------------------------------------------------


class JsonlExporter(SpanExporter):
    """Write each finished span as one JSON line. Attributes that hold JSON are parsed."""

    def __init__(self, path: Path):
        self.path = path

    def export(self, spans: list[ReadableSpan]) -> SpanExportResult:
        with self.path.open("a") as f:
            for span in spans:
                f.write(json.dumps(span_record(span)) + "\n")
        return SpanExportResult.SUCCESS


def span_record(span: ReadableSpan) -> dict:
    attributes = {}
    for key, value in (span.attributes or {}).items():
        if isinstance(value, str) and value[:1] in "[{":
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                pass
        attributes[key] = list(value) if isinstance(value, tuple) else value
    return {
        "trace_id": f"{span.context.trace_id:032x}",
        "span_id": f"{span.context.span_id:016x}",
        "parent_id": f"{span.parent.span_id:016x}" if span.parent else None,
        "name": span.name,
        "start": span.start_time,
        "seconds": round((span.end_time - span.start_time) / 1e9, 3),
        "status": span.status.status_code.name,
        "attributes": attributes,
    }


def trace_to(path: Path) -> None:
    """Send the spans of every agent run in this process to `path`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(JsonlExporter(path)))
    Agent.instrument_all(InstrumentationSettings(tracer_provider=provider))


# --- Reading: from spans back to runs ---------------------------------------------------------


@dataclass
class RunSummary:
    question: str
    answer: dict | None
    seconds: float
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    thinking: list[str] = field(default_factory=list)
    tool_calls: list[tuple[str, dict, str]] = field(default_factory=list)  # name, arguments, result
    retries: list[str] = field(default_factory=list)  # one entry per retry: why it happened

    @property
    def hosted_cost(self) -> float:
        usage = Usage(input_tokens=self.input_tokens, output_tokens=self.output_tokens)
        return float(calc_price(usage, model_ref=HOSTED_MODEL).total_price)


def read_runs(path: Path) -> list[RunSummary]:
    spans_by_trace: dict[str, list[dict]] = {}
    for line in path.read_text().splitlines():
        span = json.loads(line)
        spans_by_trace.setdefault(span["trace_id"], []).append(span)
    runs = [summarize(spans) for spans in spans_by_trace.values()]
    return [run for run in runs if run is not None]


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


def is_retry(text: str) -> bool:
    """A user turn PydanticAI adds itself, asking the model to try again."""
    return text.startswith("Your previous response failed") or "Please return text or include" in text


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


def report(runs: list[RunSummary]) -> None:
    print(f"{'question':48} {'calls':>5} {'tools':>5} {'retries':>7} {'tokens in/out':>14} {'seconds':>8} {'$ ' + HOSTED_MODEL:>18}")
    for run in runs:
        print(f"{run.question[:48]:48} {run.model_calls:5} {len(run.tool_calls):5} {len(run.retries):7} "
              f"{run.input_tokens:>7}/{run.output_tokens:<6} {run.seconds:8.1f} {run.hosted_cost:18.5f}")
    total_in, total_out = sum(r.input_tokens for r in runs), sum(r.output_tokens for r in runs)
    print(f"{'total':48} {sum(r.model_calls for r in runs):5} {sum(len(r.tool_calls) for r in runs):5} "
          f"{sum(len(r.retries) for r in runs):7} "
          f"{total_in:>7}/{total_out:<6} {sum(r.seconds for r in runs):8.1f} {sum(r.hosted_cost for r in runs):18.5f}")


def show(run: RunSummary) -> None:
    print(f"\nquestion: {run.question}")
    for i, thought in enumerate(run.thinking, 1):
        print(f"  thinking {i}: {' '.join(thought.split())[:300]}...")
    for name, arguments, result in run.tool_calls:
        print(f"  tool {name}({arguments}) -> {result[:150]}")
    for retry in run.retries:
        print(f"  retry: {retry}")
    print(f"  answer: {run.answer}")


async def main() -> None:
    traces = OUT / "l18_traces.jsonl"
    trace_to(traces)
    deps = OnCallDeps(incidents=load_incidents(Path(os.getenv("PIPELINE_DIR", SAMPLES))))
    print(f"model: {get_model_name()}, spans -> {traces.relative_to(OUT.parent)}\n")
    await chat(QUESTIONS, deps)
    spans = traces.read_text().splitlines()
    print(f"{len(spans)} spans: " + ", ".join(sorted({json.loads(s)['name'] for s in spans})) + "\n")
    runs = read_runs(traces)
    report(runs)
    show(runs[1])


if __name__ == "__main__":
    asyncio.run(main())
