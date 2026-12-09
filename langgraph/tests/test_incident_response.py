"""The capstone workflow, offline: routing, approval, idempotency, and its output format."""

import json

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from incident_response import graph as workflow
from lessons.ops import SAMPLES, Diagnosis, actions_file, checkpoint_serde, load_incidents
from tests.test_lessons import Forbidden, Stub


@pytest.fixture(autouse=True)
def resolutions(monkeypatch, tmp_path):
    path = tmp_path / "resolutions.jsonl"
    monkeypatch.setenv("RESOLUTIONS_FILE", str(path))
    return path


def run(monkeypatch, n, model):
    monkeypatch.setattr(workflow, "get_model", lambda: model)
    store = InMemoryStore()
    graph = workflow.build_graph(InMemorySaver(serde=checkpoint_serde()), store)
    config = {"configurable": {"thread_id": load_incidents()[n].incident_id}}
    return graph, config, store, graph.invoke({"incident": load_incidents()[n]}, config)


def written(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_injection_is_escalated_without_the_model(monkeypatch, resolutions) -> None:
    *_, result = run(monkeypatch, 2, Forbidden())
    assert result["status"] == "escalated"
    assert written(resolutions)[0]["decided_by"] == "rules"


def test_approval_acts_once_and_records(monkeypatch, resolutions) -> None:
    graph, config, store, result = run(monkeypatch, 1, Stub(Diagnosis(cause="dependency_down", summary="primary down")))
    assert result["__interrupt__"][0].value["proposed"]["action"] == "failover_db"
    assert written(resolutions) == []  # nothing is recorded while waiting
    graph.invoke(Command(resume={"decision": "approve", "by": "dana"}), config)
    record = written(resolutions)[0]
    assert (record["status"], record["action"], record["approver"]) == ("executed", "failover_db", "dana")
    assert store.get(("resolutions", "orders"), record["incident_id"]).value["status"] == "executed"
    assert len(actions_file().read_text().splitlines()) == 1


def test_rejection_records_without_acting(monkeypatch, resolutions) -> None:
    graph, config, _, _ = run(monkeypatch, 0, Stub(Diagnosis(cause="bad_deploy", summary="v4.2.0")))
    graph.invoke(Command(resume={"decision": "reject", "by": "dana"}), config)
    assert written(resolutions)[0]["status"] == "rejected"
    assert not actions_file().exists()


def test_unknown_cause_is_escalated_not_guessed(monkeypatch, resolutions) -> None:
    *_, result = run(monkeypatch, 0, Stub(Diagnosis(cause="unknown", summary="?")))
    assert result["remediation"].action == "escalate"


def test_resolutions_are_written_once(resolutions) -> None:
    resolution = workflow.Resolution.model_validate(json.loads((SAMPLES / "resolutions.jsonl").read_text().splitlines()[0]))
    workflow.write_resolution(resolution)
    workflow.write_resolution(resolution)
    assert len(written(resolutions)) == 1


def test_pipeline_samples_match_this_stage() -> None:
    """The files exchanged with Flink (input) and PydanticAI (output) parse with our models."""
    assert [i.incident_id for i in load_incidents()] == ["INC-67985d22", "INC-5bac1d21", "INC-5fcf7015"]
    for line in (SAMPLES / "resolutions.jsonl").read_text().splitlines():
        workflow.Resolution.model_validate_json(line)
