"""The two custom Actions of the log-triage agent, shared by the YAML and Python-API apps.

    InputEvent ──> triage_log ──ChatRequestEvent──> built-in chat/tool loop
                       │                               (lookup_known_issue)
                       │ critical record or budget spent    │
                       ▼                                    ▼ ChatResponseEvent
                   OutputEvent  <──────────────  emit_triage_result

Rules for these functions (docs/production/03-failures-and-backpressure.md): nothing
about an event may make them raise, because an exception fails the whole job. Failures
become ``dead_letter`` outputs instead.
"""

from __future__ import annotations

import traceback

from flink_agents.api.agents.types import OutputSchema
from flink_agents.api.chat_message import ChatMessage
from flink_agents.api.events.chat_event import ChatRequestEvent, ChatResponseEvent
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.runner_context import RunnerContext

from log_triage import backends, triage_logic as logic
from log_triage.types import LogRecord

CHAT_MODEL = "chat_model"  # the chat model setup's resource name


def _count(ctx: RunnerContext, name: str) -> None:
    group = ctx.action_metric_group
    if group is not None:  # None when not running on Flink
        group.get_counter(name).inc()


def _dead_letter(ctx: RunnerContext, stage: str, error: str, record: dict | None) -> None:
    _count(ctx, "deadLetters")
    ctx.send_event(OutputEvent(output=logic.dead_letter_record(stage, error, record)))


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
