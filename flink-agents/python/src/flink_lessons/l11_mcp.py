"""Lesson 11: tools and prompts from an MCP server.

An `@mcp_server` resource points at an MCP endpoint. Every tool and prompt the server offers
becomes a resource of the agent, by name: the chat setup lists `lookup_known_issue` in its
tools and uses `triage` as its prompt, exactly like local ones. A chat request then carries
only the prompt's arguments (`prompt_args`).

The lesson starts the server (flink_lessons.ops_mcp_server) in a subprocess, runs the job,
and stops the server.

Run:  uv run python -m flink_lessons.l11_mcp
"""

import socket
import subprocess
import sys
import time

from flink_agents.api.agents.agent import Agent
from flink_agents.api.decorators import action, chat_model_setup, mcp_server
from flink_agents.api.events.chat_event import ChatRequestEvent, ChatResponseEvent
from flink_agents.api.events.event import Event, InputEvent, OutputEvent
from flink_agents.api.resource import ResourceDescriptor, ResourceName
from flink_agents.api.runner_context import RunnerContext

from flink_lessons.common import chat_setup, model_name, records, run
from flink_lessons.ops_mcp_server import PORT


class McpAgent(Agent):
    @mcp_server
    @staticmethod
    def ops() -> ResourceDescriptor:
        return ResourceDescriptor(clazz=ResourceName.MCP_SERVER, endpoint=f"http://127.0.0.1:{PORT}/mcp")

    @chat_model_setup
    @staticmethod
    def triager() -> ResourceDescriptor:
        return chat_setup(
            tools=["lookup_known_issue"],  # served by the MCP server
            prompt="triage",  # also served by the MCP server
        )

    @action(InputEvent.EVENT_TYPE)
    @staticmethod
    def ask(event: Event, ctx: RunnerContext) -> None:
        record = InputEvent.from_event(event).input
        ctx.sensory_memory.set("record_id", record["id"])
        ctx.send_event(
            ChatRequestEvent(model="triager", messages=[], prompt_args={"service": record["source"], "message": record["message"]})
        )

    @action(ChatResponseEvent.EVENT_TYPE)
    @staticmethod
    def answer(event: Event, ctx: RunnerContext) -> None:
        response = ChatResponseEvent.from_event(event)
        text = str(response.error) if response.is_failed else response.response.text.strip()
        ctx.send_event(OutputEvent(output={"id": ctx.sensory_memory.get("record_id"), "answer": text}))


def wait_for_port(port: int, timeout_s: float = 20) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.3)
    raise TimeoutError(f"MCP server not listening on {port}")


def main() -> None:
    print(f"model: {model_name()}")
    server = subprocess.Popen([sys.executable, "-m", "flink_lessons.ops_mcp_server"], stderr=subprocess.DEVNULL)
    try:
        wait_for_port(PORT)
        for output in sorted(run(McpAgent(), records()), key=lambda o: o["id"]):
            print(output)
    finally:
        server.terminate()


if __name__ == "__main__":
    from flink_lessons.l11_mcp import main

    main()
