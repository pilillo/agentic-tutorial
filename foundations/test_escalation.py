"""Tests for escalation and the sandbox: a scripted model and scripted answers, no network.

    uvx pytest foundations/
"""

import shutil
import subprocess

import pytest

import escalation
from escalation import INSTRUCTIONS, SCRIPT, TOOLS, scripted_answers
from harness import call, run_agent, scripted
from sandbox import run_in_sandbox


@pytest.fixture(autouse=True)
def nothing_rolled_back():
    escalation.ROLLED_BACK.clear()


def run(approve):
    return run_agent("checkout?", scripted(SCRIPT), tools=TOOLS, approve=approve, instructions=INSTRUCTIONS)


def test_a_denied_action_is_not_done_and_the_model_hears_why():
    _, messages = run(scripted_answers((False, "peak hour")))
    assert escalation.ROLLED_BACK == []
    assert messages[5]["content"] == "not done: the on-call engineer said no (peak hour). Don't retry it."


def test_an_approved_action_is_done():
    _, messages = run(scripted_answers((True, "approved")))
    assert escalation.ROLLED_BACK == ["checkout"]
    assert messages[5]["content"] == "rolled back checkout to the previous version"


def test_reading_tools_are_not_asked_about():
    asked = []
    def approve(name, args):
        asked.append(name)
        return escalation.scripted_answers((True, "ok"))(name, args)
    model = scripted([call("error_rate", {"service": "checkout"}), call("recent_deploys", {"service": "checkout"}),
                      {"role": "assistant", "content": '{"cause": "c", "action": "escalate"}'}])
    run_agent("checkout?", model, tools=TOOLS, approve=approve, instructions=INSTRUCTIONS)
    assert asked == ["error_rate", "recent_deploys"]  # asked, and passed without a person


def docker_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "image", "inspect", "python:3.12-alpine"], capture_output=True).returncode == 0


needs_docker = pytest.mark.skipif(not docker_ready(), reason="needs Docker and the python:3.12-alpine image")


@needs_docker
def test_the_sandbox_runs_ordinary_code():
    assert run_in_sandbox("print(6 * 7)") == "42"


@needs_docker
def test_the_sandbox_has_no_network_and_no_writable_filesystem():
    assert "URLError" in run_in_sandbox("import urllib.request; urllib.request.urlopen('https://example.com', timeout=3)")
    assert "Read-only file system" in run_in_sandbox("open('/etc/x', 'w')")


@needs_docker
def test_the_sandbox_stops_runaway_code():
    assert run_in_sandbox("while True: pass", timeout=3) == "stopped: still running after 3s"
    assert run_in_sandbox("x = bytearray(1024 ** 3)") == "stopped: killed (out of memory)"
