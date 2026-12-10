"""Tests for the multi-agent patterns: scripted replies per agent, no network.

    uvx pytest foundations/
"""

import pytest

import harness
from harness import StepLimit
from multi_agent import PATTERNS, SCRIPTS, System, agent_as_tool, says


def recording(script):
    """Scripted models that also keep what each agent was given."""
    seen, replies = {}, {name: iter(turns) for name, turns in script.items()}

    def model_for(agent):
        def model(messages):
            seen.setdefault(agent.name, []).append([dict(m) for m in messages])
            return next(replies[agent.name])
        return model
    return seen, model_for


@pytest.mark.parametrize("name", PATTERNS)
def test_every_pattern_ends_with_the_deploy(name):
    _, model_for = recording(SCRIPTS[name])
    answer = PATTERNS[name](System(model_for))
    assert "v2.4.1" in (answer.get("cause") or answer.get("finding"))


def test_a_specialist_starts_from_the_coordinators_question_only():
    seen, model_for = recording(SCRIPTS["agent as a tool"])
    agent_as_tool(System(model_for))
    first_call = seen["metrics"][0]
    assert [m["role"] for m in first_call] == ["system", "user"]
    assert first_call[1]["content"] == "What is checkout's error rate?"  # not the engineer's message


def test_after_a_handoff_only_the_chosen_specialist_runs():
    seen, model_for = recording(SCRIPTS["handoff"])
    PATTERNS["handoff"](System(model_for))
    assert set(seen) == {"router", "deploys"}


def test_the_reviewer_sends_the_decision_back_with_its_reason():
    seen, model_for = recording(SCRIPTS["evaluator-optimizer"])
    system = System(model_for)
    answer = PATTERNS["evaluator-optimizer"](system)
    assert answer["action"] == "rollback" and system.calls == 8
    assert "scaling up does not undo" in seen["decider"][1][1]["content"]


def test_out_of_rounds_the_decision_is_marked_unreviewed():
    script = {**SCRIPTS["evaluator-optimizer"],
              "reviewer": [says('{"verdict": "revise", "feedback": "no"}')] * 2,
              "decider": [SCRIPTS["evaluator-optimizer"]["decider"][0]] * 2}
    _, model_for = recording(script)
    assert PATTERNS["evaluator-optimizer"](System(model_for))["unreviewed"] is True


def test_one_budget_covers_every_agent():
    _, model_for = recording(SCRIPTS["agent as a tool"])
    with pytest.raises(StepLimit, match="budget of 5"):
        agent_as_tool(System(model_for, max_calls=5))


def test_a_plan_is_checked_before_anything_runs():
    from multi_agent import check_plan
    assert check_plan('{"steps": ["deploys", "metrics"]}')["steps"] == ["deploys", "metrics"]
    for bad, reason in [('{"steps": ["rollback"]}', "unknown steps"), ('{"steps": []}', "steps"),
                        ("ask metrics, then deploys", "not a JSON object")]:
        with pytest.raises(ValueError, match=reason):
            check_plan(bad)
    with pytest.raises(ValueError, match="at most 4"):
        check_plan('{"steps": ["metrics", "metrics", "metrics", "metrics", "deploys"]}')


def test_plan_then_execute_runs_exactly_the_plan():
    seen, model_for = recording(SCRIPTS["plan, then execute"])
    PATTERNS["plan, then execute"](System(model_for))
    assert list(seen) == ["planner", "metrics", "deploys", "decider"]
