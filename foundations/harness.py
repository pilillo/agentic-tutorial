"""An agent harness from scratch: the loop every agent framework wraps.

    python3 foundations/harness.py                  # local Ollama, qwen3:1.7b
    THINK=on python3 foundations/harness.py         # and print the model's reasoning at each step
    SHOW_HTTP=on python3 foundations/harness.py     # and print what is sent to the model and what comes back
    MODEL=scripted python3 foundations/harness.py   # offline, canned model replies

Standard library only. The model is an on-call assistant: it checks a service with two
tools and answers with a JSON object the harness validates.
"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Callable

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("MODEL", "qwen3:1.7b")
THINK = os.getenv("THINK") == "on"  # let the model reason before each step, and print it
SHOW_HTTP = os.getenv("SHOW_HTTP") == "on"  # print every request body and reply

Message = dict
Model = Callable[[list[Message]], Message]

# ---- tools: plain functions, plus a JSON schema the model reads ----------------------------

ERROR_RATES = {"checkout": 0.12, "search": 0.001}
DEPLOYS = {"checkout": "v2.4.1 at 14:02: payment client timeout lowered from 30s to 3s", "search": "none in 24h"}


def error_rate(service: str) -> str:
    return f"{ERROR_RATES[service]:.1%} of requests failing in the last 15 minutes"


def recent_deploys(service: str) -> str:
    return DEPLOYS[service]


TOOLS = {"error_rate": error_rate, "recent_deploys": recent_deploys}


def tool_schema(name: str, description: str) -> dict:
    service = {"type": "string", "enum": sorted(ERROR_RATES)}
    parameters = {"type": "object", "properties": {"service": service}, "required": ["service"]}
    return {"type": "function", "function": {"name": name, "description": description, "parameters": parameters}}


TOOL_SCHEMAS = [
    tool_schema("error_rate", "Share of failing requests for a service."),
    tool_schema("recent_deploys", "Deploys to a service in the last 24 hours."),
]

# ---- the answer: what the harness accepts as "done" ----------------------------------------

INSTRUCTIONS = """You are an on-call assistant. Check the service with the tools before answering.
When you know the cause, reply with only a JSON object:
{"cause": "<one sentence>", "action": "rollback" | "scale_up" | "escalate"}"""

ACTIONS = {"rollback", "scale_up", "escalate"}


def validate(content: str) -> dict:
    """Parse and check the final answer; the error message goes back to the model."""
    text = content.strip().strip("`").removeprefix("json").strip()  # models often wrap JSON in a code fence
    try:
        answer = json.loads(text)
    except json.JSONDecodeError:
        raise ValueError("the reply is not a JSON object") from None
    if not isinstance(answer, dict) or not isinstance(answer.get("cause"), str):
        raise ValueError('"cause" must be a string')
    if answer.get("action") not in ACTIONS:
        raise ValueError(f'"action" must be one of {sorted(ACTIONS)}')
    return answer


# ---- the model: one HTTP call per turn -----------------------------------------------------


def request_body(messages: list[Message], schemas: list[dict] = TOOL_SCHEMAS) -> dict:
    """Everything the model gets in one step: the whole conversation, plus every tool's schema."""
    return {"model": MODEL, "messages": messages, "tools": schemas, "stream": False,
            "think": THINK, "options": {"temperature": 0}}


def ollama(messages: list[Message], schemas: list[dict] = TOOL_SCHEMAS) -> Message:
    body = request_body(messages, schemas)
    request = urllib.request.Request(f"{OLLAMA_URL}/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.load(response)["message"]


def scripted(turns: list[Message]) -> Model:
    """A fake model that replays fixed replies: for tests and offline runs."""
    replies = iter(turns)
    return lambda messages: next(replies)


def call(name: str, arguments: dict | str) -> Message:
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": arguments}}]}


SCRIPT = [
    call("error_rate", {"service": "checkout"}),
    call("recent_deploys", {"service": "checkout"}),
    {"role": "assistant", "content": "The deploy lowered a timeout; roll it back."},  # not JSON: retried
    {"role": "assistant", "content": '{"cause": "v2.4.1 lowered the payment timeout to 3s", "action": "rollback"}'},
]

# ---- the loop ------------------------------------------------------------------------------


def shown(model: Model) -> Model:
    """Wrap a model so each step prints the request body and the reply, as JSON."""
    step = 0

    def wrapped(messages: list[Message]) -> Message:
        nonlocal step
        step += 1
        print(f"---- step {step}: request\n{json.dumps(request_body(messages), indent=1)}")
        reply = model(messages)
        print(f"---- step {step}: reply\n{json.dumps(reply, indent=1)}")
        return reply
    return wrapped


class StepLimit(RuntimeError):
    pass


Approve = Callable[[str, dict], tuple[bool, str]]  # (tool, arguments) -> (allowed, why)


def run_tool(name: str, arguments: dict | str, tools: dict = TOOLS, approve: Approve | None = None) -> str:
    """Run one tool call. A failure becomes text for the model, not an exception."""
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else arguments
        if approve is not None:  # a person decides before the tool runs (see escalation.py)
            allowed, why = approve(name, args)
            if not allowed:
                return f"not done: the on-call engineer said no ({why}). Don't retry it."
        return tools[name](**args)
    except KeyError as e:
        return f"error: unknown tool or service {e}"
    except Exception as e:  # the model may pass wrong arguments: tell it, let it retry
        return f"error: {type(e).__name__}: {e}"


def run_agent(question: str, model: Model = ollama, max_steps: int = 8, tools: dict = TOOLS,
              approve: Approve | None = None, instructions: str = INSTRUCTIONS) -> tuple[dict, list[Message]]:
    messages: list[Message] = [{"role": "system", "content": instructions}, {"role": "user", "content": question}]
    for _ in range(max_steps):
        reply = model(messages)
        messages.append(reply)
        calls = reply.get("tool_calls") or []
        if calls:  # the model wants data: run every tool, append the results, ask again
            for c in calls:
                name, arguments = c["function"]["name"], c["function"]["arguments"]
                messages.append({"role": "tool", "tool_name": name, "content": run_tool(name, arguments, tools, approve)})
            continue
        try:  # no tool calls: this is meant to be the answer
            if not any(m["role"] == "tool" for m in messages):
                raise ValueError("you answered without checking the service; call the tools first")
            return validate(reply.get("content", "")), messages
        except ValueError as e:
            messages.append({"role": "user", "content": f"Invalid answer: {e}. Reply with only the JSON object."})
    raise StepLimit(f"no valid answer after {max_steps} model calls")


def print_transcript(messages: list[Message]) -> None:
    for m in messages[1:]:
        if m["role"] == "user":
            print(f"user      {m['content']}")
        elif m["role"] == "tool":
            print(f"  tool    {m['tool_name']} -> {m['content']}")
        elif m.get("tool_calls"):
            if m.get("thinking"):
                print(f"  thinks  {' '.join(m['thinking'].split())}")
            for c in m["tool_calls"]:
                print(f"model     calls {c['function']['name']}({c['function']['arguments']})")
        else:
            if m.get("thinking"):
                print(f"  thinks  {' '.join(m['thinking'].split())}")
            print(f"model     {m['content'].strip()}")


def main() -> None:
    model = scripted(SCRIPT) if MODEL == "scripted" else ollama
    if SHOW_HTTP:
        model = shown(model)
    question = "Checkout has been failing since about 14:00. What should we do?"
    answer, messages = run_agent(question, model)
    print_transcript(messages)
    print(f"\nanswer after {sum(m['role'] == 'assistant' for m in messages)} model calls: {answer}")


if __name__ == "__main__":
    main()
