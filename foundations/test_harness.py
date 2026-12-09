"""Tests for the harness, with a scripted model: no network.

    uvx pytest foundations/
"""

import pytest

from harness import SCRIPT, StepLimit, call, run_agent, scripted, shown


def answer(content: str) -> dict:
    return {"role": "assistant", "content": content}


def test_tool_results_go_back_to_the_model():
    result, messages = run_agent("checkout?", scripted(SCRIPT))
    assert result == {"cause": "v2.4.1 lowered the payment timeout to 3s", "action": "rollback"}
    tools = [m for m in messages if m["role"] == "tool"]
    assert [t["tool_name"] for t in tools] == ["error_rate", "recent_deploys"]
    assert tools[0]["content"].startswith("12.0%")


def test_an_invalid_answer_is_sent_back_with_the_reason():
    _, messages = run_agent("checkout?", scripted(SCRIPT))
    retries = [m["content"] for m in messages if m["role"] == "user"][1:]
    assert retries == ["Invalid answer: the reply is not a JSON object. Reply with only the JSON object."]


def test_a_failing_tool_becomes_a_message_not_a_crash():
    model = scripted([call("error_rate", {"service": "payments"}), answer('{"cause": "unknown", "action": "escalate"}')])
    result, messages = run_agent("payments?", model)
    assert messages[3] == {"role": "tool", "tool_name": "error_rate", "content": "error: unknown tool or service 'payments'"}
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
