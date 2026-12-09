"""The Flink Agents lessons (src/flink_lessons), tested the two ways lesson 13 describes.

Unit: call an action with a fake RunnerContext; no Flink, milliseconds.
End to end: run a lesson's job on the MiniCluster with the scripted model; seconds.
"""

import os

import pytest
from flink_agents.api.chat_message import ChatMessage
from flink_agents.api.chat_result import ChatResult, TokenUsage
from flink_agents.api.events.chat_event import ChatRequestEvent, ChatResponseEvent
from flink_agents.api.events.event import Event, InputEvent

from flink_lessons import l01_workflow_agent, l02_chat_models_and_prompts, l06_events_and_branching, l07_memory, l09_durable_execution
from flink_lessons.common import records
from test_actions import FakeContext, FakeMemory  # tests/ is on sys.path under pytest


class Memory(FakeMemory):
    def is_exist(self, path) -> bool:
        return path in self.values


class Context(FakeContext):
    def __init__(self) -> None:
        super().__init__()
        self.sensory_memory = Memory()
        self.short_term_memory = Memory()

    def get_resource(self, name, resource_type):
        return getattr(l02_chat_models_and_prompts.ExplainAgent, name)()  # the declared Prompt


def record(record_id: str) -> dict:
    return next(r for r in records() if r["id"] == record_id)


def test_l01_classifies_by_level() -> None:
    ctx = Context()
    l01_workflow_agent.LevelAgent.classify(InputEvent(input=record("r3")), ctx)
    assert ctx.outputs() == [{"id": "r3", "source": "orders", "level": "ERROR"}]


def test_l02_asks_with_the_rendered_prompt_then_answers() -> None:
    ctx = Context()
    l02_chat_models_and_prompts.ExplainAgent.ask(InputEvent(input=record("r5")), ctx)
    request = ctx.events[0]
    assert isinstance(request, ChatRequestEvent) and "postgres-primary" in request.messages[0].text
    result = ChatResult(message=ChatMessage.assistant("the db is down"), usage=TokenUsage(prompt_tokens=50, completion_tokens=5))
    l02_chat_models_and_prompts.ExplainAgent.answer(ChatResponseEvent.success(request.id, result), ctx)
    assert ctx.outputs() == [{"id": "r5", "explanation": "the db is down", "tokens": "50+5"}]


@pytest.mark.parametrize(("record_id", "kind", "severity"), [("r3", "Classified", 3), ("r1", "Classified", 2), ("r2", "Classified", 1), ("r6", "Suspicious", 3)])
def test_l06_routes_by_rules(record_id, kind, severity) -> None:
    ctx = Context()
    l06_events_and_branching.RoutingAgent.route(InputEvent(input=record(record_id)), ctx)
    event: Event = ctx.events[0]
    assert (event.type, event.get_attr("severity")) == (kind, severity)


def test_l07_short_term_memory_counts_per_key() -> None:
    ctx = Context()  # one key's memory, as Flink gives each key its own
    for _ in range(2):
        ctx.sensory_memory = Memory()  # a new run starts with empty sensory memory
        l07_memory.MemoryAgent.remember(InputEvent(input=record("r3")), ctx)
    assert [o["runs_for_key"] for o in ctx.outputs()] == [1, 2]
    assert not any(o["sensory_before"] for o in ctx.outputs())


def test_l09_side_effect_goes_through_durable_execute(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(l09_durable_execution, "TICKETS", tmp_path / "tickets.log")
    monkeypatch.setattr(l09_durable_execution, "CRASHED", tmp_path / "crashed")
    (tmp_path / "crashed").touch()  # no simulated crash in a unit test
    ctx = Context()
    l09_durable_execution.DurableAgent.handle(InputEvent(input=record("r3")), ctx)
    assert ctx.durable_calls == ["ticket:r3"] and ctx.outputs() == [{"id": "r3", "ticket": "TCK-r3"}]


@pytest.mark.skipif(not os.getenv("JAVA_HOME"), reason="needs a JDK (JAVA_HOME) to start the MiniCluster")
def test_l13_whole_job_runs_offline_with_the_scripted_model(monkeypatch) -> None:
    """End to end: the real job, prompts, events and built-in chat action; no model server."""
    monkeypatch.setenv("LESSON_MODEL", "scripted")
    from flink_lessons.common import run

    outputs = run(l02_chat_models_and_prompts.ExplainAgent(), records()[:2])
    assert sorted(o["id"] for o in outputs) == ["r1", "r2"]
    assert all(o["explanation"].startswith("scripted answer to: You explain log lines") for o in outputs)


@pytest.mark.skipif(not os.getenv("JAVA_HOME"), reason="needs a JDK (JAVA_HOME) to start the MiniCluster")
def test_l06_trigger_conditions_on_the_minicluster() -> None:
    """The CEL conditions are evaluated by the runtime, so only a real job tests them."""
    from flink_lessons.common import run

    outputs = run(l06_events_and_branching.RoutingAgent(), records())
    assert {o["id"]: o["branch"] for o in outputs} == {"r1": "ticket", "r3": "page", "r4": "ticket", "r5": "page", "r6": "human review"}
