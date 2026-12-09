---
title: "Lesson 13: Testing"
description: "Unit-test actions with a fake context; run the whole job offline with a scripted model."
order: 13
---

# Lesson 13: Testing

**Goal:** test the lessons without a model server, at two levels.
**Files:** [`l13_testing.py`](../python/src/flink_lessons/l13_testing.py),
[`testing.py`](../python/src/flink_lessons/testing.py),
[`tests/test_lessons.py`](../python/tests/test_lessons.py)

## The idea

1. **Unit: call an action with a fake `RunnerContext`.** Actions are functions of an event
   and a context. A fake context records the events sent and holds memory in dicts, and checks
   values with Flink Agents' own `validate_memory_value`. Milliseconds, no JVM.
2. **End to end: run the real job with a scripted model.** A `BaseChatModelSetup` subclass is
   a model like any other to the runtime. With `LESSON_MODEL=scripted`, `chat_setup()`
   returns `ScriptedModel`, and the whole job runs: resources, prompt rendering, events, the
   built-in chat action. Seconds, no model server. It's the Flink equivalent of `MODEL=test`
   in the PydanticAI and LangGraph projects.

## The code

<!-- excerpt: ../python/src/flink_lessons/testing.py#ScriptedModel -->
```python
class ScriptedModel(BaseChatModelSetup):
    """Answers every request with a fixed sentence naming the first words it was asked."""

    def open(self) -> None:
        """Nothing to connect to."""

    @property
    def model_kwargs(self) -> dict[str, Any]:
        return {}

    def chat(self, messages: Sequence[ChatMessage], **kwargs: Any) -> ChatResult:
        prompt = messages[-1].text
        return ChatResult(
            message=ChatMessage.assistant(f"scripted answer to: {prompt[:60]}"),
            usage=TokenUsage(prompt_tokens=len(prompt.split()), completion_tokens=5),
        )
```

<!-- excerpt: ../python/src/flink_lessons/common.py#chat_setup -->
```python
def chat_setup(**options) -> ResourceDescriptor:
    """The chat model setup every lesson uses: Ollama, or the scripted model offline.

    LESSON_MODEL=scripted swaps in flink_lessons.testing.ScriptedModel (lesson 13), the way
    MODEL=test does in the PydanticAI and LangGraph projects. The descriptor is built when
    the job's plan is built, in this process, so the variable only needs to be set here.
    """
    if os.getenv("LESSON_MODEL") == "scripted":
        return ResourceDescriptor(clazz="flink_lessons.testing.ScriptedModel", connection="ollama", model="scripted", **options)
    return ResourceDescriptor(
        clazz=ResourceName.ChatModel.OLLAMA_SETUP, connection="ollama", model=model_name(), temperature=0, think=False, **options
    )
```

<!-- excerpt: ../python/tests/test_lessons.py#test_l02_asks_with_the_rendered_prompt_then_answers,test_l13_whole_job_runs_offline_with_the_scripted_model -->
```python
def test_l02_asks_with_the_rendered_prompt_then_answers() -> None:
    ctx = Context()
    l02_chat_models_and_prompts.ExplainAgent.ask(InputEvent(input=record("r5")), ctx)
    request = ctx.events[0]
    assert isinstance(request, ChatRequestEvent) and "postgres-primary" in request.messages[0].text
    result = ChatResult(message=ChatMessage.assistant("the db is down"), usage=TokenUsage(prompt_tokens=50, completion_tokens=5))
    l02_chat_models_and_prompts.ExplainAgent.answer(ChatResponseEvent.success(request.id, result), ctx)
    assert ctx.outputs() == [{"id": "r5", "explanation": "the db is down", "tokens": "50+5"}]


@pytest.mark.skipif(not os.getenv("JAVA_HOME"), reason="needs a JDK (JAVA_HOME) to start the MiniCluster")
def test_l13_whole_job_runs_offline_with_the_scripted_model(monkeypatch) -> None:
    """End to end: the real job, prompts, events and built-in chat action; no model server."""
    monkeypatch.setenv("LESSON_MODEL", "scripted")
    from flink_lessons.common import run

    outputs = run(l02_chat_models_and_prompts.ExplainAgent(), records()[:2])
    assert sorted(o["id"] for o in outputs) == ["r1", "r2"]
    assert all(o["explanation"].startswith("scripted answer to: You explain log lines") for o in outputs)
```

## Run it

```text
$ uv run python -m flink_lessons.l13_testing
--- job finished: 6 inputs, 6 outputs, 8s
{'id': 'r1', 'explanation': 'scripted answer to: You explain log lines to an on-call engineer. Service: payme', 'tokens': '28+5'}
{'id': 'r2', 'explanation': 'scripted answer to: You explain log lines to an on-call engineer. Service: searc', 'tokens': '25+5'}
...
$ uv run pytest -q tests/test_lessons.py
10 passed in 16.60s
```

## What can go wrong

- **Actions can't be inherited.** The first try subclassed lesson 2's agent to replace its model:
  `RuntimeError: Inherited @action 'ExplainAgent.ask' is not supported; declare on the concrete
  agent.` Hence the switch in `chat_setup()` rather than a test subclass.
- **Trigger conditions, async actions and the built-in actions only run in a job.** A unit test
  of the action functions misses them; keep a few end-to-end tests (here, the CEL conditions of
  lesson 6 and the chat flow of lesson 2).
- **Offline tests don't measure the model.** Every quality problem in lessons 3, 4, 5 and 11
  passes these tests. Use evals for that: `log_triage.evals` and
  [production page 6](../../docs/production/06-evals.md).

## In the other frameworks

- **PydanticAI** ([lesson 8](../../pydantic-ai/docs/08-testing.md)): `TestModel`,
  `FunctionModel`, `agent.override()`.
- **LangGraph** ([lesson 14](../../langgraph/docs/14-testing.md)): an offline chat model,
  stubs, in-memory checkpointers.

**Next:** [Lesson 14: YAML, Python and Java](14-yaml-python-java.md)
