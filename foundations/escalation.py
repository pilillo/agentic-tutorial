"""Escalation: the harness asks a person before a tool that changes something.

    python3 foundations/escalation.py                   # local Ollama; you answer at the prompt
    MODEL=scripted python3 foundations/escalation.py    # offline: canned model, scripted answer

The agent gets one more tool, rollback, which acts on a system. Reading tools run freely; for
rollback the loop stops and asks the on-call engineer. A "no", with its reason, goes back to
the model as the tool's result, so it can answer without the action.
"""

from __future__ import annotations

import harness
from harness import Approve, call, run_agent, scripted, tool_schema

ROLLED_BACK: list[str] = []  # stands in for the deploy system


def rollback(service: str) -> str:
    ROLLED_BACK.append(service)
    return f"rolled back {service} to the previous version"


TOOLS = {**harness.TOOLS, "rollback": rollback}
SCHEMAS = harness.TOOL_SCHEMAS + [tool_schema("rollback", "Roll a service back to its previous version.")]
CHANGES_SOMETHING = {"rollback"}  # tools that need a person's yes

INSTRUCTIONS = harness.INSTRUCTIONS + (
    "\nYou may call rollback(service) if a deploy caused the failure; a person approves it first."
)


def ask_the_engineer(name: str, args: dict) -> tuple[bool, str]:
    """The approval step: reading tools pass, anything that changes a system waits for a yes."""
    if name not in CHANGES_SOMETHING:
        return True, ""
    answer = input(f"  approve {name}({args})? [y/N] ").strip().lower()
    if answer == "y":
        return True, "approved"
    return False, input("  why not? ").strip() or "no reason given"


def scripted_answers(*answers: tuple[bool, str]) -> Approve:
    """For tests and offline runs: the person's answers, in order."""
    queue = list(answers)
    return lambda name, args: (True, "") if name not in CHANGES_SOMETHING else queue.pop(0)


SCRIPT = [
    call("recent_deploys", {"service": "checkout"}),
    call("rollback", {"service": "checkout"}),
    {"role": "assistant", "content": '{"cause": "v2.4.1 lowered the payment timeout to 3s", "action": "rollback"}'},
]


def main() -> None:
    offline = harness.MODEL == "scripted"
    model = scripted(SCRIPT) if offline else (lambda messages: harness.chat_completion(messages, SCHEMAS))
    approve = scripted_answers((False, "peak hour, page the checkout team first")) if offline else ask_the_engineer
    question = "Checkout has been failing since about 14:00. Fix it."
    answer, messages = run_agent(question, model, tools=TOOLS, approve=approve, instructions=INSTRUCTIONS)
    harness.print_transcript(messages)
    print(f"\nanswer: {answer}\nrolled back: {ROLLED_BACK or 'nothing'}")


if __name__ == "__main__":
    main()
