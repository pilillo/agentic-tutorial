"""Tests for the harness, with a scripted model: no network.

    uvx pytest foundations/
"""

import pytest

from harness import SCRIPT, StepLimit, as_scratchpad, call, fit_context, run_agent, scripted, shown


def answer(content: str) -> dict:
    return {"role": "assistant", "content": content}


def test_tool_results_go_back_to_the_model():
    result, messages = run_agent("checkout?", scripted(SCRIPT))
    assert result == {"cause": "v2.4.1 lowered the payment timeout to 3s", "action": "rollback"}
    tools = [m for m in messages if m["role"] == "tool"]
    assert [t["name"] for t in tools] == ["error_rate", "recent_deploys"]
    assert tools[0]["content"].startswith("12.0%")


def test_an_invalid_answer_is_sent_back_with_the_reason():
    _, messages = run_agent("checkout?", scripted(SCRIPT))
    retries = [m["content"] for m in messages if m["role"] == "user"][1:]
    assert retries == ["Invalid answer: the reply is not a JSON object. Reply with only the JSON object."]


def test_a_failing_tool_becomes_a_message_not_a_crash():
    model = scripted([call("error_rate", {"service": "payments"}), answer('{"cause": "unknown", "action": "escalate"}')])
    result, messages = run_agent("payments?", model)
    assert messages[3]["content"] == "error: unknown tool or service 'payments'"
    assert result["action"] == "escalate"


def test_arguments_as_a_json_string_are_accepted():
    model = scripted([call("recent_deploys", '{"service": "search"}'), answer('{"cause": "none", "action": "escalate"}')])
    _, messages = run_agent("search?", model)
    assert messages[3]["content"] == "none in 24h"


def test_the_step_limit_stops_a_model_that_never_finishes():
    model = scripted([call("error_rate", {"service": "checkout"})] * 10)
    with pytest.raises(StepLimit):
        run_agent("checkout?", model, max_steps=3)


def test_an_answer_before_any_tool_call_is_refused():
    model = scripted([answer('{"cause": "guess", "action": "escalate"}'), call("error_rate", {"service": "checkout"}),
                      answer('{"cause": "12% errors", "action": "escalate"}')])
    result, messages = run_agent("checkout?", model)
    assert "without checking the service" in messages[3]["content"]
    assert result["cause"] == "12% errors"


def test_shown_prints_each_request_and_reply(capsys):
    run_agent("checkout?", shown(scripted(SCRIPT)))
    out = capsys.readouterr().out
    assert out.count("request\n") == 4 and '"tool_calls"' in out and '"tools"' in out


def test_the_scratchpad_string_has_the_react_layout():
    _, messages = run_agent("checkout?", scripted(SCRIPT))
    kinds = [line.split(":")[0] for line in as_scratchpad(messages).splitlines()]
    assert kinds == ["Question", "Action", "Observation", "Action", "Observation", "Answer", "Harness", "Answer"]


def full_run() -> list:
    return run_agent("checkout?", scripted(SCRIPT))[1][:-1]  # what the model got before its last step


def test_within_budget_the_model_sees_everything():
    messages = full_run()
    assert fit_context(messages, max_tokens=10_000) is messages


def test_compaction_keeps_the_question_the_latest_steps_and_old_tool_results_only():
    messages = full_run()  # steps: error_rate, recent_deploys, a refused answer
    view = fit_context(messages, max_tokens=10, keep_steps=2)
    assert view[:2] == messages[:2]
    assert "error_rate" in view[2]["content"] and "12.0%" in view[2]["content"]
    assert [m["role"] for m in view[3:]] == ["assistant", "tool", "assistant", "user"]  # no call split from its result


def test_the_models_own_claims_never_become_notes():
    model_claim = {"role": "assistant", "content": "The database is down, I am sure."}
    retry = {"role": "user", "content": "Invalid answer: ..."}
    messages = full_run()[:4] + [model_claim, retry] + full_run()[4:]
    notes = fit_context(messages, max_tokens=10, keep_steps=1)[2]["content"]
    assert "database" not in notes and "12.0%" in notes


def test_a_sliding_window_drops_old_steps_without_notes():
    view = fit_context(full_run(), max_tokens=10, keep_steps=1, compact=False)
    assert [m["role"] for m in view] == ["system", "user", "assistant", "user"]


def test_the_request_carries_only_what_the_api_accepts():
    from harness import request_body
    record = [{"role": "system", "content": "s"}, {"role": "user", "content": "q"},
              {"role": "assistant", "content": "", "reasoning": "hmm", "tool_calls": []},
              {"role": "tool", "tool_call_id": "call_1", "name": "error_rate", "content": "12%"}]
    sent = request_body(record)["messages"]
    assert "reasoning" not in sent[2] and "name" not in sent[3] and sent[3]["tool_call_id"] == "call_1"
