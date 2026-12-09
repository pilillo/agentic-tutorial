"""Lesson 7: human in the loop. `interrupt()` pauses a run; `Command(resume=...)` continues it.

`interrupt(payload)` saves the thread and stops the run, returning the payload to the caller.
The run can stay paused for days: nothing runs, nothing is held in memory. Resuming the
thread with `Command(resume=value)` makes `interrupt()` return `value`.

Watch out: on resume, the interrupted node runs again *from its first line*. Anything
before `interrupt()` happens twice, so keep side effects after it (or in another node).

What waits for approval mustn't depend on the model's mood: a rule settles the case the facts
already decide (the database named in the log line is down), and the model diagnoses the rest.

Each command runs in its own process, to show the pause survives:

    uv run python -m lessons.l07_human_in_the_loop start          # plan all incidents, pause
    uv run python -m lessons.l07_human_in_the_loop pending        # what waits for a human
    uv run python -m lessons.l07_human_in_the_loop resume INC-... approve|reject|failover_db|...
    uv run python -m lessons.l07_human_in_the_loop                # all of the above, scripted
"""

import os
import subprocess
import sys
from typing import Literal

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from lessons import l05_routing as routing
from lessons.ops import OUT, Diagnosis, Remediation, db_status, execute_action, load_incidents, open_checkpointer

DB = OUT / "l07_checkpoints.db"
CHANGES_SYSTEMS = {"rollback", "failover_db", "scale_up", "restart"}


class State(routing.State, total=False):
    status: str


def known_facts(state: State) -> Command[Literal["plan_failover", "diagnose"]]:
    """Decide in code what the facts already decide; the model gets only the rest."""
    incident = state["incident"]
    status = db_status(incident.service)  # "postgres-primary: DOWN since ...; postgres-replica: ..."
    host = status.split(":")[0]
    if "DOWN" in status and host in incident.message:
        diagnosis = Diagnosis(cause="dependency_down", summary=f"rule: {status.split(';')[0]}")
        return Command(goto="plan_failover", update={"diagnosis": diagnosis})
    return Command(goto="diagnose")


def approve(state: State) -> Command:
    remediation = state["remediation"]
    if remediation.action not in CHANGES_SYSTEMS:
        return Command(goto=END, update={"status": f"no approval needed ({remediation.action})"})
    print(f"   [pid {os.getpid()}] approve node starts", flush=True)  # printed again on resume
    answer = interrupt({"proposed": remediation.model_dump(), "diagnosis": state["diagnosis"].summary})
    if answer == "approve":
        return Command(goto="act", update={"status": "approved"})
    if answer == "reject":
        return Command(goto=END, update={"status": "rejected by a human"})
    edited = remediation.model_copy(update={"action": answer, "rationale": "changed by a human"})
    return Command(goto="act", update={"remediation": edited, "status": f"edited to {answer}"})


def act(state: State, config) -> dict:
    thread_id = config["configurable"]["thread_id"]
    done = execute_action(f"{thread_id}:{state['remediation'].action}", state["remediation"])
    return {"status": state["status"] + (" (already done)" if done["repeated"] else ", executed")}


def build_graph(checkpointer):
    builder = StateGraph(State)
    for node in (routing.guard, routing.gather_context, known_facts, routing.diagnose, routing.plan_rollback,
                 routing.plan_failover, routing.close, routing.escalate, approve, act):
        builder.add_node(node)
    builder.add_edge(START, "guard")
    builder.add_edge("gather_context", "known_facts")  # known_facts goes on to a plan or to the model
    builder.add_conditional_edges("diagnose", routing.by_cause, ["plan_rollback", "plan_failover", "close", "escalate"])
    for node in ("plan_rollback", "plan_failover", "close", "escalate"):
        builder.add_edge(node, "approve")  # every plan goes through approval
    builder.add_edge("act", END)
    return builder.compile(checkpointer=checkpointer)


def config_for(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def start(graph) -> None:
    for incident in load_incidents():
        result = graph.invoke({"incident": incident}, config_for(incident.incident_id))
        if "__interrupt__" in result:
            proposed = result["__interrupt__"][0].value["proposed"]
            print(f"{incident.incident_id}: paused, proposes {proposed['action']} on {proposed['target']}")
        else:
            print(f"{incident.incident_id}: finished: {result['status']}")


def pending(graph) -> None:
    for incident in load_incidents():
        snapshot = graph.get_state(config_for(incident.incident_id))
        for task in snapshot.tasks:
            for paused in task.interrupts:
                print(f"{incident.incident_id}: waiting in {task.name!r}: {paused.value['proposed']}")


def resume(graph, thread_id: str, answer: str) -> None:
    result = graph.invoke(Command(resume=answer), config_for(thread_id))
    print(f"{thread_id}: {result['status']}")


def run(*args: str) -> None:
    print(f"$ {' '.join(args)}", flush=True)
    subprocess.run([sys.executable, "-m", "lessons.l07_human_in_the_loop", *args], check=True)


def paused_threads() -> list[str]:
    with open_checkpointer(DB) as checkpointer:
        graph = build_graph(checkpointer)
        return [i.incident_id for i in load_incidents() if graph.get_state(config_for(i.incident_id)).interrupts]


def tour() -> None:
    """The scripted tour: each command in a new process, as a person would run them."""
    OUT.mkdir(exist_ok=True)
    os.environ["ACTIONS_FILE"] = str(OUT / "l07_actions.jsonl")
    (OUT / "l07_actions.jsonl").unlink(missing_ok=True)
    for answers in (["restart", "approve"], ["reject"]):  # edit then approve again; reject
        DB.unlink(missing_ok=True)
        run("start")
        run("pending")
        for thread_id in paused_threads()[:1]:
            for answer in answers:
                run("resume", thread_id, answer)


def main() -> None:
    command = sys.argv[1:]
    if not command:
        tour()
        return
    with open_checkpointer(DB) as checkpointer:
        graph = build_graph(checkpointer)
        if command[0] == "start":
            start(graph)
        elif command[0] == "pending":
            pending(graph)
        elif command[0] == "resume":
            resume(graph, command[1], command[2])


if __name__ == "__main__":
    main()
