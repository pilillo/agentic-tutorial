"""Lesson 9: durable side effects. The Functional API, and why actions still need a key.

`@entrypoint` + `@task` are LangGraph's other API: plain Python control flow instead of a
graph, with the same checkpointer underneath. Each finished task's result is saved; when a
crashed run is resumed, finished tasks return their saved result instead of running again.

That protects a side effect only once its task has *returned*. A crash after the effect
but before the return (the process dies right after the HTTP call succeeded) reruns the
task on resume, and the action happens twice, unless the action itself is idempotent.

The lesson crashes a worker process at two points and resumes it each time:
  A) after `execute` returned, in a later task  -> `execute` is not run again
  B) inside `execute`, after acting              -> `execute` runs again: a naive action
     acts twice, the keyed one (ops.execute_action) notices and does nothing

Run:  uv run python -m lessons.l09_durable_side_effects
"""

import functools
import json
import os
import subprocess
import sys

from langgraph.func import entrypoint, task

from lessons.ops import OUT, Incident, Remediation, actions_file, execute_action, load_incidents, open_checkpointer

DB = OUT / "l09_checkpoints.db"
print = functools.partial(print, flush=True)


def crash_if(point: str) -> None:
    if os.getenv("CRASH_AT") == point:
        print(f"   [pid {os.getpid()}] killed at {point}")
        os._exit(1)


@task
def plan(incident: Incident) -> Remediation:
    print(f"   [pid {os.getpid()}] task plan")
    return Remediation(action="rollback", target=incident.service, rationale="bad deploy")


@task
def execute(key: str, remediation: Remediation) -> dict:
    print(f"   [pid {os.getpid()}] task execute")
    if os.getenv("NAIVE"):  # no key: every call acts
        with actions_file().open("a") as handle:
            handle.write(json.dumps({"key": None, "action": remediation.action}) + "\n")
        print(f"   >>> EXECUTED {remediation.action} on {remediation.target} (no key)")
        done = {"repeated": False}
    else:
        done = execute_action(key, remediation)
    crash_if("inside_execute")
    return done


@task
def notify(incident: Incident, done: dict) -> str:
    print(f"   [pid {os.getpid()}] task notify")
    crash_if("notify")
    return f"{incident.incident_id}: {'already done' if done['repeated'] else 'done'}"


def build(checkpointer):
    @entrypoint(checkpointer=checkpointer)
    def respond(incident: Incident) -> str:
        remediation = plan(incident).result()
        done = execute(f"{incident.incident_id}:{remediation.action}", remediation).result()
        return notify(incident, done).result()

    return respond


def worker(resume: bool) -> None:
    incident = load_incidents()[0]
    with open_checkpointer(DB) as checkpointer:
        result = build(checkpointer).invoke(None if resume else incident, {"configurable": {"thread_id": "t1"}}, durability="sync")
        print(f"   [pid {os.getpid()}] result: {result}")


def scenario(title: str, crash_at: str, naive: bool = False) -> None:
    print(f"\n{title}")
    DB.unlink(missing_ok=True)
    actions_file().unlink(missing_ok=True)
    env = os.environ | {"CRASH_AT": crash_at} | ({"NAIVE": "1"} if naive else {})
    for attempt, extra in ((1, env), (2, os.environ | ({"NAIVE": "1"} if naive else {}))):
        args = [sys.executable, "-m", "lessons.l09_durable_side_effects", "worker"] + (["resume"] if attempt == 2 else [])
        code = subprocess.run(args, env=extra).returncode
        print(f"   attempt {attempt} exit code {code}")
    print(f"   actions recorded: {len(actions_file().read_text().splitlines())}")


def main() -> None:
    if sys.argv[1:2] == ["worker"]:
        worker(resume="resume" in sys.argv)
        return
    OUT.mkdir(exist_ok=True)
    os.environ["ACTIONS_FILE"] = str(OUT / "l09_actions.jsonl")
    scenario("A) killed in a later task: the finished execute task is not rerun", "notify")
    scenario("B) killed inside execute, after acting, naive action", "inside_execute", naive=True)
    scenario("B) killed inside execute, after acting, keyed action", "inside_execute")


if __name__ == "__main__":
    main()
