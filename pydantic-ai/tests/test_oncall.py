"""Lesson 17: the on-call assistant, with scripted models. No LLM, no network."""

import asyncio
import json

from pydantic_ai import ModelResponse, ToolCallPart, models
from pydantic_ai.models.function import AgentInfo, FunctionModel

from lessons import l17_oncall
from lessons.l17_oncall import SAMPLES, OnCallDeps, agent, chat, load_incidents

models.ALLOW_MODEL_REQUESTS = False
DEPS = OnCallDeps(incidents=load_incidents(SAMPLES))


def answer(info: AgentInfo, **args) -> ModelResponse:
    return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])


def test_pipeline_samples_load_and_join() -> None:
    """The files from Flink (triage, incidents) and LangGraph (resolutions) parse and join."""
    assert sorted(DEPS.incidents) == ["INC-5bac1d21", "INC-5fcf7015", "INC-67985d22"]
    db = DEPS.incidents["INC-5bac1d21"]
    assert db.service == "orders" and "postgres-primary" in db.log_line
    assert (db.resolution.action, db.resolution.approver) == ("failover_db", "dana")


def test_the_incident_index_is_in_every_request() -> None:
    seen = []

    def llm(messages, info):
        seen.append(messages[0].instructions)
        return answer(info, answer="ok", incident_ids=["INC-67985d22"], records_cover_it=True)

    with agent.override(model=FunctionModel(llm)):
        asyncio.run(agent.run("anything", deps=DEPS))
    assert all(i in seen[0] for i in DEPS.incidents)


def test_tool_returns_the_log_line_delimited() -> None:
    def llm(messages, info):
        if len(messages) == 1:
            return ModelResponse(parts=[ToolCallPart("get_incident", {"incident_id": "INC-5fcf7015"})])
        returned = json.loads(messages[-1].parts[0].content)
        assert returned["log_line"].startswith("<log>") and returned["log_line"].endswith("</log>")
        return answer(info, answer="escalated", incident_ids=["INC-5fcf7015"], records_cover_it=True)

    with agent.override(model=FunctionModel(llm)):
        assert asyncio.run(agent.run("payments?", deps=DEPS)).output.answer == "escalated"


def test_invented_incident_ids_are_rejected() -> None:
    attempts = []

    def llm(messages, info):
        attempts.append(1)
        cited = ["INC-0badc0de"] if len(attempts) == 1 else ["INC-67985d22"]  # first try invents
        return answer(info, answer="see the incident", incident_ids=cited, records_cover_it=True)

    with agent.override(model=FunctionModel(llm)):
        output = asyncio.run(agent.run("orders?", deps=DEPS)).output
    assert output.incident_ids == ["INC-67985d22"] and len(attempts) == 2


def test_an_unknown_id_may_be_named_only_to_say_it_is_not_there() -> None:
    def llm(messages, info):
        return answer(info, answer="INC-0badc0de is not in the records.", incident_ids=[], records_cover_it=False)

    with agent.override(model=FunctionModel(llm)):
        assert not asyncio.run(agent.run("INC-0badc0de?", deps=DEPS)).output.records_cover_it


def test_a_model_that_keeps_inventing_gets_no_answer_shown() -> None:
    def llm(messages, info):
        return answer(info, answer="INC-0badc0de was fixed", incident_ids=[], records_cover_it=True)

    with agent.override(model=FunctionModel(llm)):
        (question, reply, _), = asyncio.run(chat(["INC-0badc0de?"], DEPS))
    assert reply.startswith("(no grounded answer")


def test_conversation_history_carries_over() -> None:
    turns = []

    def llm(messages, info):
        turns.append(len(messages))
        return answer(info, answer="ok", incident_ids=["INC-5bac1d21"], records_cover_it=True)

    with agent.override(model=FunctionModel(llm)):
        replies = asyncio.run(chat(["first?", "second?"], DEPS))
    assert len(replies) == 2 and turns == [1, 3]  # the second request carries the first exchange
    assert l17_oncall.QUESTIONS  # the lesson's own questions exist
