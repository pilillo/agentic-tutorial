---
title: "Lesson 14: Testing"
description: "Test nodes as functions, replace the model, and assert on checkpoints and interrupts."
order: 14
---

# Lesson 14: Testing

**Goal:** test every graph in this tutorial in under a second, with no model.
**Files:** [`tests/test_lessons.py`](../tests/test_lessons.py),
[`tests/test_incident_response.py`](../tests/test_incident_response.py),
[`tests/conftest.py`](../tests/conftest.py)

## The idea

Three techniques, from cheapest to most complete:

1. **Nodes are plain functions.** Call one with a state dict and check the update it returns.
2. **Replace the model.** `MODEL=test` (set for every test by `conftest.py`) makes
   `get_model()` return `TestChatModel`, which calls every tool once and returns placeholder
   data that passes the schema. When a test needs a *specific* answer, patch `get_model` with a
   stub that returns it.
3. **Run the compiled graph** with `InMemorySaver` and assert on what it saved: which node is
   next, what an interrupt carries, what a resume did.

## The code

A stub that returns one structured answer, and one that fails if the model is called:

<!-- excerpt: ../tests/test_lessons.py#Stub,Forbidden -->
```python
class Stub:
    """A model that returns one fixed structured answer: exact, for routing tests."""

    def __init__(self, answer):
        self.answer = answer
        self.calls = 0

    def with_structured_output(self, schema):
        return self

    def invoke(self, *args, **kwargs):
        self.calls += 1
        return self.answer


class Forbidden:
    def __getattr__(self, name):
        raise AssertionError("the model must not be called")
```

Routing, for every cause, and a guard that must not call the model:

<!-- excerpt: ../tests/test_lessons.py#test_routing_maps_each_cause_to_a_plan,test_guard_escalates_injection_without_calling_the_model -->
```python
@pytest.mark.parametrize(
    ("cause", "action"),
    [("bad_deploy", "rollback"), ("dependency_down", "failover_db"), ("known_issue", "none"), ("unknown", "escalate")],
)
def test_routing_maps_each_cause_to_a_plan(monkeypatch, cause, action) -> None:
    monkeypatch.setattr("lessons.l03_llm_structured.get_model", lambda: Stub(Diagnosis(cause=cause, summary="s")))
    result = l05_routing.build_graph().invoke({"incident": incident(1)})
    assert result["remediation"].action == action


def test_guard_escalates_injection_without_calling_the_model(monkeypatch) -> None:
    monkeypatch.setattr("lessons.l03_llm_structured.get_model", lambda: Forbidden())
    result = l05_routing.build_graph().invoke({"incident": incident(2)})
    assert result["remediation"].action == "escalate" and result["route"].startswith("guard")
```

An interrupt, an approval, and a second approval that must not act again:

<!-- excerpt: ../tests/test_lessons.py#test_interrupt_waits_then_approval_acts_once -->
```python
def test_interrupt_waits_then_approval_acts_once(monkeypatch) -> None:
    graph = approval_graph(monkeypatch)
    config = {"configurable": {"thread_id": incident(0).incident_id}}
    paused = graph.invoke({"incident": incident(0)}, config)
    assert paused["__interrupt__"][0].value["proposed"]["action"] == "rollback"
    assert not actions_file().exists()  # nothing happened before the human answered
    assert graph.invoke(Command(resume="approve"), config)["status"] == "approved, executed"
    graph.invoke(Command(resume="approve"), config)  # a second approval of a finished thread
    assert len(actions_file().read_text().splitlines()) == 1
```

Crashes are simulated with an exception instead of `os._exit` (which would kill pytest):
`test_resume_after_a_failure_skips_finished_steps` and `test_finished_tasks_are_not_rerun`.

## Run it

```bash
uv run pytest -v
```

```text
25 passed in 0.75s
```

The tests also check that the docs' code is up to date (`test_docs.py`, below) and that the
pipeline sample files parse with this project's models (`test_pipeline_samples_match_this_stage`).

## What can go wrong

- **`TestChatModel` always picks the first enum value**, so it always takes the same branch.
  Use it to check that everything is wired, and a stub to check each branch.
- **Patch where the name is looked up.** Lesson 5 imports `diagnose` from lesson 3, which
  calls `get_model` from *its* module: the patch target is
  `lessons.l03_llm_structured.get_model`, not `lessons.l05_routing.get_model`.
- **Offline tests don't measure quality.** Every failure in lessons 3, 4, 10, 11 and 12 came
  from the real model, and none would fail a test here. For quality, score the real model on
  cases, as in PydanticAI [lesson 16](../../pydantic-ai/docs/16-evals.md) and
  [production page 6](../../docs/production/06-evals.md).

## In the other frameworks

- **PydanticAI** ([lesson 8](../../pydantic-ai/docs/08-testing.md)): `TestModel` and
  `FunctionModel` are built in, with `agent.override(model=...)`.
- **Flink Agents** ([lesson 13](../../flink-agents/docs/13-testing.md)): keep decisions in
  plain functions and test actions with a fake `RunnerContext`. Running the job needs a
  MiniCluster and is slow, so do it in a few end-to-end runs.

**Next:** [The incident-response workflow](15-incident-response.md)
