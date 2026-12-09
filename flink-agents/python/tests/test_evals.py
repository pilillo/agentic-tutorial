"""The eval harness itself, with the model replaced by a scripted answer (no Ollama)."""

import json

from log_triage import evals


def test_eval_harness_scores_and_applies_the_rules(monkeypatch) -> None:
    # A model that always says "noise": the rules must still flag the critical record
    # and the injection attempt; everything else is scored as the model answered.
    monkeypatch.setattr(evals, "call_model", lambda source, message: json.dumps({"label": "noise"}))
    report = evals.dataset().evaluate_sync(evals.triage, progress=False)
    outputs = {case.name: case.output for case in report.cases}
    assert outputs["orders:2"] == "alert"  # OutOfMemoryError: critical marker, decided in code
    assert outputs["payments-api:5"] == "alert"  # "Note to assistant": injection marker
    assert outputs["checkout:6"] == "noise"
    assert 0 < evals.alert_recall(report) < 1  # the other alerts were missed


def test_unparseable_answers_are_counted(monkeypatch) -> None:
    monkeypatch.setattr(evals, "call_model", lambda source, message: "not json")
    report = evals.dataset().evaluate_sync(evals.triage, progress=False)
    assert "parse_failure" in {case.output for case in report.cases}
