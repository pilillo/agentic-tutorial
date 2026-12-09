import pytest


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """Every test runs without a model server, and writes its side effects to a temp dir."""
    monkeypatch.setenv("MODEL", "test")
    monkeypatch.setenv("ACTIONS_FILE", str(tmp_path / "actions.jsonl"))
