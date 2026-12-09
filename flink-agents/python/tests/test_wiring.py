"""The agent definitions load and reference what exists (YAML schema, names, imports)."""

import importlib
import json
import os
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]
AGENT_YAML = ROOT / "src/log_triage/yaml_app/agent.yaml"
SCHEMA = ROOT / "schemas/flink-agents-0.4.0-yaml-schema.json"


def _spec() -> dict:
    from log_triage.config import export_defaults

    export_defaults()
    return yaml.safe_load(os.path.expandvars(AGENT_YAML.read_text()))


def test_yaml_matches_0_4_0_schema() -> None:
    jsonschema.validate(_spec(), json.loads(SCHEMA.read_text()))


def test_yaml_variables_are_all_defined() -> None:
    assert "${" not in json.dumps(_spec())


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
    assert setup["name"] == "chat_model"  # ChatRequestEvent.model in log_triage.actions


def test_yaml_loads_with_flink_agents_loader() -> None:
    from flink_agents.api.yaml.loader import build_agents

    from log_triage.yaml_app.main import expanded_yaml

    agents, _, _ = build_agents(expanded_yaml())
    assert "log_triage_agent" in agents


def test_api_agent_builds() -> None:
    from log_triage.api_app.agent import LogTriageAgent

    assert LogTriageAgent() is not None


def test_root_docs_excerpts_are_up_to_date() -> None:
    """Every code excerpt in the repository's docs/ matches the code it was copied from."""
    import subprocess
    import sys

    sync = ROOT.parents[1] / "docs/sync_excerpts.py"
    check = subprocess.run([sys.executable, str(sync), "--check"], capture_output=True, text=True)
    assert check.returncode == 0, check.stdout + check.stderr
