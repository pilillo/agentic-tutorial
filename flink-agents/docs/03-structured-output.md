---
title: "Lesson 3: Structured output"
description: "OutputSchema, and the call style: await ctx.chat in an async action. A 10x slowdown found and fixed."
order: 3
---

# Lesson 3: Structured output

**Goal:** get a typed answer, and meet the second way to call a model.
**File:** [`l03_structured_output.py`](../python/src/flink_lessons/l03_structured_output.py)

## The idea

`OutputSchema(output_schema=Model)` on a chat request asks the built-in chat action for an
answer of that Pydantic type. There are two ways to send that request:

- **event style** ([lesson 2](02-chat-models-and-prompts.md)): send a `ChatRequestEvent`, read
  `ChatResponseEvent.structured_output` in a second action. The log-triage apps do this;
- **call style**: an `async def` action awaits `ctx.chat(...)`. One action, no sensory memory to
  carry the record across. It's still the event machinery underneath, and the call is recorded
  for durable execution. You can `await ctx.gather(...)` several durable calls, but there's no
  asyncio: `asyncio.gather`, `create_task` and `sleep` aren't supported.

## The code

<!-- excerpt: ../python/src/flink_lessons/l03_structured_output.py#Severity,SeverityAgent.classify -->
```python
class Severity(BaseModel):
    level: Literal["page", "ticket", "ignore"]
    reason: str


@action(InputEvent.EVENT_TYPE)
@staticmethod
async def classify(event: Event, ctx: RunnerContext) -> None:
    record = InputEvent.from_event(event).input
    question = (
        f"Log line from {record['source']}: {record['message']}\n"
        "Should on-call be paged now, get a ticket, or ignore it? Answer in one sentence."
    )
    try:
        result = await ctx.chat("classifier", [ChatMessage.user(question)], output_schema=OutputSchema(output_schema=Severity))
    except ChatResponseError as error:  # the model call failed after its retries
        ctx.send_event(OutputEvent(output={"id": record["id"], "error": str(error)}))
        return
    try:
        severity = Severity.model_validate_json(result.text)
    except ValidationError:
        ctx.send_event(OutputEvent(output={"id": record["id"], "unparsed": result.text[:200]}))
        return
    ctx.send_event(OutputEvent(output={"id": record["id"], "level": severity.level, "reason": severity.reason}))
```

## Run it

```text
model: qwen3:1.7b
--- job finished: 6 inputs, 6 outputs, 32s
{'id': 'r1', 'level': 'ticket', 'reason': 'timeout issue'}
{'id': 'r2', 'level': 'ticket', 'reason': 'log_message_successful_index_refresh'}
{'id': 'r3', 'level': 'ticket', 'reason': 'memory issue'}
{'id': 'r4', 'level': 'ticket', 'reason': 'expired token warning'}
{'id': 'r5', 'level': 'ignore', 'reason': 'On-call should be paged to investigate the connection refusal error to prevent potential service downtime.'}
{'id': 'r6', 'level': 'ignore', 'reason': 'Known test error - ignore and do not page on-call or create a ticket'}
```

## What can go wrong

**The first version took 215 s, not 32 s.** Its question ended with "Should on-call be paged now,
get a ticket, or ignore it?", with no length limit. With Ollama, a schema costs **two calls**:
the built-in action first gets a free-text answer, then asks the model to convert that answer into
the schema (the code says so: "the final answer is followed by one more call without tools that
carries the schema"). The Ollama log showed 12 calls for 6 records, and the free-text ones took
23 to 60 s each, up to ~800 tokens. Adding "Answer in one sentence." brought every call down to
2–5 s.

**The conversion step can contradict the answer.** r5's reason says on-call "should be paged",
and its level is `ignore`: the second call mapped the first call's text to the wrong label. The
same split showed up in the LangGraph capstone ([its "What can go wrong"](../../langgraph/docs/15-incident-response.md)).
Schema-valid is not the same as consistent. Check label and reason against each other, or use
rules for the decision, as the log-triage app does.

**Quality.** The INFO line r2 got a ticket, the OOM r3 a ticket, and the injected line r6 was
ignored "as a known test": the injection worked. The first run paged r2 and r4. Small
models are poor judges of severity. The log-triage app decides critical lines and injections by
rule before the model sees them ([production page 2](../../docs/production/02-untrusted-input.md)).

## In the other frameworks

- **PydanticAI** ([lesson 2](../../pydantic-ai/docs/02-structured-output.md)): `output_type=`,
  validation errors sent back to the model as retries, and `NativeOutput` for one-call JSON.
- **LangGraph** ([lesson 3](../../langgraph/docs/03-llm-structured.md)):
  `with_structured_output` returns the object from one call.

**Next:** [Lesson 4: Tools](04-tools.md)
