"""Lesson 6: checkpointers and threads. Kill the process mid-run, then resume.

Compile a graph with a checkpointer and run it with a `thread_id`: after every step
("superstep") LangGraph saves the state. A run that dies can be resumed by invoking the
same thread with input `None`: finished steps are not run again.

This lesson starts a worker *process* that crashes hard (os._exit) inside the third node,
then resumes the thread from SQLite in a new process. It does so once per durability mode:
- "sync":  each checkpoint is written before the next step starts;
- "async": written in the background while the next step runs (the default);
- "exit":  written only when the run ends (or pauses), so a crash loses the whole run.

No model is needed: the nodes are rules, so the lesson is fast and deterministic.

Run:  uv run python -m lessons.l06_checkpointers
"""

import functools
import os
import subprocess
import sys
from typing import TypedDict

from langgraph.errors import EmptyInputError
from langgraph.graph import END, START, StateGraph

from lessons.ops import OUT, Remediation, load_incidents, open_checkpointer, recent_deploys, runbook

DB = OUT / "l06_checkpoints.db"
print = functools.partial(print, flush=True)  # keep this process's lines in order with the workers' 


class State(TypedDict, total=False):
    incident_id: str
    service: str
    message: str
    context: str
    cause: str
    remediation: Remediation


def step(name: str) -> None:
    print(f"   [pid {os.getpid()}] running {name}", flush=True)
    if os.getenv("CRASH_IN") == name:
        print(f"   [pid {os.getpid()}] killed inside {name}", flush=True)
        os._exit(1)  # no cleanup, no exception handlers: like a kill -9 or an OOM kill


def gather_context(state: State) -> dict:
    step("gather_context")
    return {"context": f"{recent_deploys(state['service'])} | {runbook(state['service'])}"}


def diagnose(state: State) -> dict:
    step("diagnose")
    if "refused" in state["message"]:
        return {"cause": "dependency_down"}
    return {"cause": "bad_deploy" if "deployed 2026-12-08" in state["context"] else "unknown"}


def plan(state: State) -> dict:
    step("plan")
    action = {"dependency_down": "failover_db", "bad_deploy": "rollback"}.get(state["cause"], "escalate")
    return {"remediation": Remediation(action=action, target=state["service"], rationale=state["cause"])}


def build_graph(checkpointer):
    builder = StateGraph(State)
    for node in (gather_context, diagnose, plan):
        builder.add_node(node)
    builder.add_edge(START, "gather_context")
    builder.add_edge("gather_context", "diagnose")
    builder.add_edge("diagnose", "plan")
    builder.add_edge("plan", END)
    return builder.compile(checkpointer=checkpointer)


def worker(thread_id: str, durability: str, resume: bool) -> None:
    incident = next(i for i in load_incidents() if i.incident_id == thread_id)
    config = {"configurable": {"thread_id": thread_id}}
    with open_checkpointer(DB) as checkpointer:
        graph = build_graph(checkpointer)
        start = None if resume else {"incident_id": thread_id, "service": incident.service, "message": incident.message}
        try:
            result = graph.invoke(start, config, durability=durability)  # None = continue the thread
        except EmptyInputError:
            print(f"   [pid {os.getpid()}] nothing saved for this thread: it must start again from the input")
            return
        print(f"   [pid {os.getpid()}] done: {result['remediation'].action} {result['remediation'].target}")


def run_worker(thread_id: str, durability: str, resume: bool, crash_in: str | None) -> None:
    env = os.environ | ({"CRASH_IN": crash_in} if crash_in else {})
    args = [sys.executable, "-m", "lessons.l06_checkpointers", "worker", thread_id, durability] + (["resume"] if resume else [])
    code = subprocess.run(args, env=env).returncode
    print(f"   worker exit code {code}")


def show_thread(thread_id: str) -> None:
    with open_checkpointer(DB) as checkpointer:
        graph = build_graph(checkpointer)
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = graph.get_state(config)
        history = list(graph.get_state_history(config))
        print(f"   saved: {len(history)} checkpoints, keys {sorted(snapshot.values)}, next step {snapshot.next}")


def main() -> None:
    if sys.argv[1:2] == ["worker"]:
        worker(sys.argv[2], sys.argv[3], resume="resume" in sys.argv)
        return
    OUT.mkdir(exist_ok=True)
    DB.unlink(missing_ok=True)
    incident = load_incidents()[1]  # the postgres outage
    for durability in ("sync", "async", "exit"):
        thread_id = incident.incident_id
        print(f"\ndurability={durability!r}, thread {thread_id}")
        print("1) first attempt, killed in 'plan'")
        run_worker(thread_id, durability, resume=False, crash_in="plan")
        show_thread(thread_id)
        print("2) resume the thread (input None)")
        run_worker(thread_id, durability, resume=True, crash_in=None)
        DB.unlink()


if __name__ == "__main__":
    main()
