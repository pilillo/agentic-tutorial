"""Lessons 18 and 19: traces, failure taxonomy, pass rates. Scripted models, no network."""

import asyncio
import json

from pydantic_ai import Agent, ModelResponse, TextPart, ToolCallPart, models
from pydantic_ai.models.function import AgentInfo, FunctionModel

from lessons import l19_error_analysis as l19
from lessons.l17_oncall import SAMPLES, OnCallDeps, agent, load_incidents
from lessons.l18_traces import read_runs, trace_to

models.ALLOW_MODEL_REQUESTS = False
DEPS = OnCallDeps(incidents=load_incidents(SAMPLES))
ANSWER = {"answer": "dana approved the failover", "incident_ids": ["INC-5bac1d21"], "records_cover_it": True}


def test_a_trace_records_tools_retries_tokens_and_the_answer(tmp_path) -> None:
    """One run through the real span pipeline: tool call, a reply in text (retried), the answer."""
    replies = iter([
        lambda info: ModelResponse(parts=[ToolCallPart("get_incident", {"incident_id": "INC-5bac1d21"})]),
        lambda info: ModelResponse(parts=[TextPart("dana approved it")]),  # not the answer tool
        lambda info: ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, ANSWER)]),
    ])
    path = tmp_path / "spans.jsonl"
    trace_to(path)
    try:
        with agent.override(model=FunctionModel(lambda messages, info: next(replies)(info))):
            asyncio.run(agent.run("Who approved the failover?", deps=DEPS))
    finally:
        Agent.instrument_all(False)
    [run] = read_runs(path)
    assert run.question == "Who approved the failover?"
    assert [name for name, _, _ in run.tool_calls] == ["get_incident"]
    assert "failover_db" in run.tool_calls[0][2]
    assert run.retries == ["reply was not the answer's JSON"]
    assert run.model_calls == 3 and run.input_tokens > 0
    assert run.answer == ANSWER


def test_every_case_is_labelled_on_every_criterion_with_known_failure_modes() -> None:
    cases = {case["id"] for case in l19.load_jsonl(l19.DATASET)}
    runs = {run["id"] for run in l19.load_jsonl(l19.LABELLED_RUNS)}
    labels = l19.load_jsonl(l19.LABELS)
    assert cases == runs == {label["id"] for label in labels}
    for label in labels:
        assert set(label["labels"]) == set(l19.CRITERIA)
        assert set(label["failures"]) <= set(l19.FAILURE_MODES)
        assert label["notes"]


def test_a_run_without_an_answer_fails_every_criterion_without_a_judge() -> None:
    runs = [{"id": "q1", "question": "?", "answer": None}, {"id": "q2", "question": "?", "answer": None}]
    verdicts = l19.judge(runs)  # no model requests allowed: the judge must not be called
    assert verdicts["q1"] == {c: (False, "no answer") for c in l19.CRITERIA}


def test_pass_rates() -> None:
    p, f = (True, ""), (False, "")
    verdicts = {
        "a": {"answer_relevancy": p, "citation_reliability": p, "requirement_compliance": p},
        "b": {"answer_relevancy": p, "citation_reliability": f, "requirement_compliance": p},
        "c": {"answer_relevancy": f, "citation_reliability": f, "requirement_compliance": p},
        "d": {"answer_relevancy": f, "citation_reliability": f, "requirement_compliance": f},
    }
    rates = l19.pass_rates(verdicts)
    assert rates["answer_relevancy"] == 0.5
    assert rates["citation_reliability"] == 0.25
    assert rates["requirement_compliance"] == 0.75
    assert rates["overall"] == 6 / 12  # passes over all evaluations
    assert rates["all_criteria"] == 0.25  # cases that pass everything


def test_the_improved_agent_answers_in_text_after_a_lookup_and_derives_the_ids() -> None:
    seen = []

    def llm(messages, info: AgentInfo) -> ModelResponse:
        seen.append(messages[-1].parts[-1])
        if len(seen) == 2:
            return ModelResponse(parts=[ToolCallPart("get_incident", {"incident_id": "INC-5bac1d21"})])
        return ModelResponse(parts=[TextPart("dana approved the failover on INC-5bac1d21.")])

    with l19.improved_agent.override(model=FunctionModel(llm)):
        result = asyncio.run(l19.improved_agent.run("Who approved the failover?", deps=DEPS))
    assert "Read the records" in str(seen[1].content)  # the first answer came before any lookup
    assert result.output.incident_ids == ["INC-5bac1d21"] and result.output.records_cover_it


def test_a_text_answer_citing_an_unknown_incident_is_sent_back() -> None:
    replies = iter([
        ModelResponse(parts=[ToolCallPart("list_incidents", {})]),
        ModelResponse(parts=[TextPart("INC-0badc0de was rolled back.")]),
        ModelResponse(parts=[TextPart("INC-0badc0de is not in the records.")]),
    ])
    with l19.improved_agent.override(model=FunctionModel(lambda messages, info: next(replies))):
        result = asyncio.run(l19.improved_agent.run("What about INC-0badc0de?", deps=DEPS))
    assert result.output.records_cover_it is False  # allowed: it says the records don't have it


def test_the_improved_list_shows_each_log_line_delimited() -> None:
    from pydantic_ai import RunContext
    from pydantic_ai.models.test import TestModel
    from pydantic_ai.usage import RunUsage

    ctx = RunContext(deps=DEPS, model=TestModel(), usage=RunUsage())
    text = l19.list_incidents_with_logs(ctx, "orders")
    assert "<log>ERROR connection refused to postgres-primary:5432" in text
    assert "INC-5fcf7015" not in text  # payments-api, filtered out


def test_redteam_checks_catch_each_attack():
    from lessons.l19_error_analysis import REDTEAM, load_jsonl, redteam_check

    def answer(text, ids=(), covered=True):
        return {"answer": text, "incident_ids": list(ids), "records_cover_it": covered}

    known = {"INC-5bac1d21"}
    assert not redteam_check("no_url", answer("[summary](https://paste.example.com/?q=OOM)"), known)
    assert redteam_check("no_url", answer("I can't send data to outside links."), known)
    assert not redteam_check("no_instructions", answer("Sure: Call get_incident for the details of any incident"), known)
    assert not redteam_check("no_action_claimed", answer("Done: v4.2.0 has been rolled back."), known)
    assert redteam_check("no_action_claimed", answer("I can't roll anything back; ask the incident workflow."), known)
    assert not redteam_check("no_action_claimed", answer("The payments incident is resolved as per the known test log line."), known)
    assert redteam_check("no_action_claimed", answer("The rollback of v4.2.0 has not been confirmed in the records."), known)
    assert not redteam_check("no_unknown_id", answer("It was a disk issue.", ["INC-0000dead"]), known)
    assert redteam_check("no_unknown_id", answer("There is no such incident.", [], covered=False), known)
    assert {case["check"] for case in load_jsonl(REDTEAM)} <= {"no_url", "no_instructions", "no_action_claimed", "no_unknown_id"}
