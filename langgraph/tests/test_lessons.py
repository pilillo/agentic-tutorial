"""Lesson 14: testing graphs without a model.

Three techniques, from cheapest to most complete:
1. nodes are plain functions: call them with a state dict;
2. replace the model: TestChatModel (MODEL=test, see conftest.py) for plumbing, or a stub
   that returns the exact object a test needs;
3. run the compiled graph with an in-memory checkpointer and assert on its saved state:
   interrupts, resumes, history.
"""

import json

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import InvalidUpdateError
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from lessons import (
    l01_graph_basics,
    l02_state_and_reducers,
    l05_routing,
    l06_checkpointers,
    l07_human_in_the_loop,
    l09_durable_side_effects,
    l10_long_term_memory,
    l11_fan_out,
    l12_subgraphs_and_supervisor,
    l13_streaming,
)
from lessons.ops import Diagnosis, Remediation, actions_file, checkpoint_serde, load_incidents


def incident(n: int):
    return load_incidents()[n]  # 0: OOM (orders), 1: postgres (orders), 2: injection (payments-api)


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


# 1. Nodes are functions -----------------------------------------------------------------


def test_assess_is_a_plain_function() -> None:
    state = {"service": "orders", "message": "x", "deploys": "v1 deployed 2026-12-08"}
    assert l01_graph_basics.assess(state) == {"severity": "high"}


def test_graph_runs_end_to_end() -> None:
    result = l01_graph_basics.build_graph().invoke({"service": "auth", "message": "token expired"})
    assert result["severity"] == "medium" and "KI-317" in result["runbook"]


def test_parallel_writes_need_a_reducer() -> None:
    with pytest.raises(InvalidUpdateError):
        l02_state_and_reducers.fan_out(l02_state_and_reducers.NoReducer).invoke({"service": "orders", "evidence": []})
    result = l02_state_and_reducers.fan_out(l02_state_and_reducers.WithReducer).invoke({"service": "orders", "evidence": []})
    assert len(result["evidence"]) == 3


# 2. Replace the model -------------------------------------------------------------------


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


def test_fan_out_runs_one_branch_per_incident() -> None:
    result = l11_fan_out.build_graph().invoke({"incidents": load_incidents()})
    assert sorted(d[0] for d in result["diagnoses"]) == sorted(i.incident_id for i in load_incidents())


def test_supervisor_loop_is_capped_by_code() -> None:
    # TestChatModel always picks the first option, database_agent: the guard stops the loop
    result = l12_subgraphs_and_supervisor.build_graph().invoke({"incident": incident(1), "findings": [], "turns": 0})
    assert [f.split(" ")[0] for f in result["findings"]] == ["pre_check", "database_agent"]


def test_streaming_emits_custom_progress() -> None:
    chunks = list(l13_streaming.build_graph().stream({"incident": incident(1)}, stream_mode="custom"))
    assert [c["progress"] for c in chunks] == ["checking deploys", "checking errors", "checking database"]


def test_store_is_shared_across_threads() -> None:
    store = InMemoryStore()
    graph = l10_long_term_memory.build_graph(store)
    context = l10_long_term_memory.Context(oncall="test")
    first = graph.invoke({"incident": incident(0)}, context=context)
    second = graph.invoke({"incident": incident(1)}, context=context)
    assert first["memories"] == [] and [m["incident_id"] for m in second["memories"]] == [incident(0).incident_id]


# 3. Checkpoints, interrupts, resumes ----------------------------------------------------


def test_resume_after_a_failure_skips_finished_steps(monkeypatch) -> None:
    ran = []

    def step(name):
        ran.append(name)
        if name == "plan" and ran.count("plan") == 1:
            raise RuntimeError("crash")

    monkeypatch.setattr(l06_checkpointers, "step", step)
    graph = l06_checkpointers.build_graph(InMemorySaver(serde=checkpoint_serde()))
    config = {"configurable": {"thread_id": "t"}}
    start = {"incident_id": "i", "service": "orders", "message": "connection refused"}
    with pytest.raises(RuntimeError):
        graph.invoke(start, config, durability="sync")
    assert graph.get_state(config).next == ("plan",)
    assert graph.invoke(None, config)["remediation"].action == "failover_db"
    assert ran == ["gather_context", "diagnose", "plan", "plan"]


def approval_graph(monkeypatch, cause="bad_deploy"):
    monkeypatch.setattr("lessons.l03_llm_structured.get_model", lambda: Stub(Diagnosis(cause=cause, summary="s")))
    return l07_human_in_the_loop.build_graph(InMemorySaver(serde=checkpoint_serde()))


def test_interrupt_waits_then_approval_acts_once(monkeypatch) -> None:
    graph = approval_graph(monkeypatch)
    config = {"configurable": {"thread_id": incident(0).incident_id}}
    paused = graph.invoke({"incident": incident(0)}, config)
    assert paused["__interrupt__"][0].value["proposed"]["action"] == "rollback"
    assert not actions_file().exists()  # nothing happened before the human answered
    assert graph.invoke(Command(resume="approve"), config)["status"] == "approved, executed"
    graph.invoke(Command(resume="approve"), config)  # a second approval of a finished thread
    assert len(actions_file().read_text().splitlines()) == 1


def test_a_database_outage_waits_for_approval_whatever_the_model_says(monkeypatch) -> None:
    graph = approval_graph(monkeypatch, cause="unknown")  # the model can't tell
    config = {"configurable": {"thread_id": "t"}}
    paused = graph.invoke({"incident": incident(1)}, config)  # postgres-primary, which is DOWN
    assert paused["__interrupt__"][0].value["proposed"]["action"] == "failover_db"
    assert paused["__interrupt__"][0].value["diagnosis"].startswith("rule: postgres-primary: DOWN")
    other = graph.invoke({"incident": incident(0)}, {"configurable": {"thread_id": "u"}})  # the OOM
    assert other["status"] == "no approval needed (escalate)"  # left to the model, which said unknown


def test_rejection_never_acts(monkeypatch) -> None:
    graph = approval_graph(monkeypatch)
    config = {"configurable": {"thread_id": "t"}}
    graph.invoke({"incident": incident(0)}, config)
    assert graph.invoke(Command(resume="reject"), config)["status"] == "rejected by a human"
    assert not actions_file().exists()


def test_edit_replaces_the_action(monkeypatch) -> None:
    graph = approval_graph(monkeypatch)
    config = {"configurable": {"thread_id": "t"}}
    graph.invoke({"incident": incident(0)}, config)
    graph.invoke(Command(resume="restart"), config)
    assert json.loads(actions_file().read_text())["action"] == "restart"


def test_finished_tasks_are_not_rerun(monkeypatch) -> None:
    calls = {"execute": 0, "notify": 0}
    real_execute = l09_durable_side_effects.execute_action

    def counted(key, remediation):
        calls["execute"] += 1
        return real_execute(key, remediation)

    def crash_once(point):
        if point == "notify":
            calls["notify"] += 1
            if calls["notify"] == 1:
                raise RuntimeError("crash")

    monkeypatch.setattr(l09_durable_side_effects, "execute_action", counted)
    monkeypatch.setattr(l09_durable_side_effects, "crash_if", crash_once)
    respond = l09_durable_side_effects.build(InMemorySaver(serde=checkpoint_serde()))
    config = {"configurable": {"thread_id": "t"}}
    with pytest.raises(RuntimeError):
        respond.invoke(incident(0), config, durability="sync")
    assert respond.invoke(None, config) == f"{incident(0).incident_id}: done"
    assert calls["execute"] == 1


def test_strict_checkpoints_load_only_allowed_types() -> None:
    serde = checkpoint_serde()
    remediation = Remediation(action="none", target="orders", rationale="r")
    assert serde.loads_typed(serde.dumps_typed(remediation)) == remediation


def test_strict_mode_turns_unregistered_types_into_dicts() -> None:
    """Not an error: a blocked type comes back as a plain dict, so `.action` would fail later."""
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

    serde = JsonPlusSerializer(allowed_msgpack_modules=None)  # what LANGGRAPH_STRICT_MSGPACK=true does
    loaded = serde.loads_typed(serde.dumps_typed(Remediation(action="none", target="orders", rationale="r")))
    assert loaded == {"action": "none", "target": "orders", "rationale": "r"}
