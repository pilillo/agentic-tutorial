"""Scaffold checks only: schema, references, imports, explicit failure.

They do not assert any triage behaviour, because none is implemented yet.
"""

import importlib
import json
from pathlib import Path

import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
AGENT_YAML = ROOT / "src/log_triage/yaml_app/agent.yaml"
SCHEMA = ROOT / "schemas/flink-agents-0.4.0-yaml-schema.json"


def _spec() -> dict:
    return yaml.safe_load(AGENT_YAML.read_text())


def test_yaml_matches_0_4_0_schema() -> None:
    jsonschema.validate(_spec(), json.loads(SCHEMA.read_text()))


def test_yaml_function_references_resolve() -> None:
    agent = _spec()["agents"][0]
    for entry in agent["actions"] + agent["tools"]:
        module, qualname = entry["function"].split(":")
        target = importlib.import_module(module)
        for part in qualname.split("."):
            target = getattr(target, part)
        assert callable(target)


def test_yaml_name_graph() -> None:
    agent = _spec()["agents"][0]
    names = lambda key: {r["name"] for r in agent[key]}  # noqa: E731
    setup = agent["chat_model_setups"][0]
    assert setup["connection"] in names("chat_model_connections")
    assert setup["prompt"] in names("prompts")
    assert set(setup["tools"]) <= names("tools")
    assert setup["name"] == "chat_model"  # ChatRequestEvent.model in triage_log


def test_yaml_loads_with_flink_agents_loader() -> None:
    from flink_agents.api.yaml.loader import build_agents

    agents, _, _ = build_agents(AGENT_YAML)
    assert "log_triage_agent" in agents


def test_api_agent_imports() -> None:
    from log_triage.api_app.agent import LogTriageAgent

    assert LogTriageAgent() is not None


@pytest.mark.parametrize(
    "ref",
    [
        "log_triage.yaml_app.actions:triage_log",
        "log_triage.yaml_app.actions:emit_triage_result",
        "log_triage.api_app.agent:LogTriageAgent.triage_log",
        "log_triage.api_app.agent:LogTriageAgent.emit_triage_result",
    ],
)
def test_action_skeletons_fail_explicitly(ref: str) -> None:
    module, qualname = ref.split(":")
    fn = importlib.import_module(module)
    for part in qualname.split("."):
        fn = getattr(fn, part)
    with pytest.raises(NotImplementedError):
        fn(None, None)


@pytest.mark.parametrize(
    "ref",
    [
        "log_triage.yaml_app.tools:lookup_known_issue",
        "log_triage.api_app.agent:LogTriageAgent.lookup_known_issue",
    ],
)
def test_tool_skeletons_fail_explicitly(ref: str) -> None:
    module, qualname = ref.split(":")
    fn = importlib.import_module(module)
    for part in qualname.split("."):
        fn = getattr(fn, part)
    fn = getattr(fn, "func", fn)  # unwrap if the @tool decorator wraps the callable
    with pytest.raises(NotImplementedError):
        fn("request")
