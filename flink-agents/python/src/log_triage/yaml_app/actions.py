"""Custom Actions referenced by agent.yaml (``log_triage.yaml_app.actions:<name>``).

Framework wiring is complete; business bodies are user-owned and fail explicitly.
"""

from flink_agents.api.events.event import Event
from flink_agents.api.runner_context import RunnerContext


def triage_log(event: Event, ctx: RunnerContext) -> None:
    """Trigger: ``input``. Starts one agent run per LogRecord.

    Framework facts (0.4.0):
    - ``event`` is an InputEvent; ``event.input`` is a ``log_triage.types.LogRecord``.
    - ``ctx.short_term_memory`` is keyed state for the record's ``source`` and persists
      across records of that key; values must be checkpoint-stable primitives
      (str/int/float/bool/bytes/list/dict with str keys).
    - Starting the built-in chat/tool loop means
      ``ctx.send_event(ChatRequestEvent(model="chat_model", messages=[...], prompt_args={...}))``
      (``flink_agents.api.events.chat_event``).

    TODO(user):
    - State: what per-source history to keep, how large it may grow, when to evict.
    - Transformation: which history and fields go into the messages / prompt_args.
    - Errors: behaviour for malformed or unknown records.
    """
    raise NotImplementedError(
        "TODO(user): update per-source state and send ChatRequestEvent(model='chat_model')"
    )


def emit_triage_result(event: Event, ctx: RunnerContext) -> None:
    """Trigger: ``chat_response``. Ends the run.

    Framework facts (0.4.0): ``event`` is a ChatResponseEvent; the model's final text is
    ``event.response.text``. Emitting ``OutputEvent(output=...)``
    (``flink_agents.api.events.event``) sends a record to the output DataStream.

    TODO(user):
    - Output: the triage result shape (e.g. decision, reason) and how to parse it.
    - State: whether the decision is written back to short-term memory.
    - Errors: behaviour when the response cannot be parsed.
    """
    raise NotImplementedError(
        "TODO(user): parse the chat response and emit OutputEvent"
    )
