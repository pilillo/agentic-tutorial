"""Command line for the incident-response workflow.

    uv run python -m incident_response run [--samples ../pipeline/samples]   start new incidents
    uv run python -m incident_response pending                               what waits for a human
    uv run python -m incident_response approve INC-... --by dana [--action restart]
    uv run python -m incident_response reject INC-... --by dana
    uv run python -m incident_response resolutions                           the stage's output

Every command is its own process: state lives in out/checkpoints.db (threads) and
out/memory.db (past resolutions, shared by all threads); INCIDENT_RESPONSE_DIR moves them.
"""

import argparse
import json
import os
from contextlib import contextmanager
from pathlib import Path

from langgraph.store.sqlite import SqliteStore
from langgraph.types import Command

from incident_response.graph import build_graph, resolutions_file
from lessons.ops import OUT, SAMPLES, load_incidents, open_checkpointer


@contextmanager
def open_graph():
    state_dir = Path(os.getenv("INCIDENT_RESPONSE_DIR", OUT))
    state_dir.mkdir(parents=True, exist_ok=True)
    with open_checkpointer(state_dir / "checkpoints.db") as checkpointer, SqliteStore.from_conn_string(str(state_dir / "memory.db")) as store:
        store.setup()
        yield build_graph(checkpointer, store)


def config_for(incident_id: str) -> dict:
    return {"configurable": {"thread_id": incident_id}}


def describe(result: dict) -> str:
    if "__interrupt__" in result:
        proposed = result["__interrupt__"][0].value["proposed"]
        return f"waiting for approval: {proposed['action']} on {proposed['target']}"
    return f"{result['status']} ({result['remediation'].action})"


def run(samples: Path) -> None:
    with open_graph() as graph:
        for incident in load_incidents(samples):
            config = config_for(incident.incident_id)
            if graph.get_state(config).values:  # one thread per incident: never start twice
                print(f"{incident.incident_id}: already started, skipped")
                continue
            print(f"{incident.incident_id} {incident.service}: {describe(graph.invoke({'incident': incident}, config))}")


def pending() -> None:
    with open_graph() as graph:
        for thread in sorted({c.config["configurable"]["thread_id"] for c in graph.checkpointer.list(None)}):
            for paused in graph.get_state(config_for(thread)).interrupts:
                v = paused.value
                print(f"{thread} {v['service']}: proposes {v['proposed']['action']}")
                print(f"   log:       {v['log'][:100]}")
                print(f"   diagnosis: {v['diagnosis']['cause']}: {v['diagnosis']['summary'][:160]}")


def answer(incident_id: str, decision: str, by: str, action: str | None) -> None:
    with open_graph() as graph:
        config = config_for(incident_id)
        if not graph.get_state(config).interrupts:
            print(f"{incident_id}: nothing waits for approval")
            return
        result = graph.invoke(Command(resume={"decision": decision, "by": by, "action": action}), config)
        print(f"{incident_id}: {describe(result)}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="incident_response")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run").add_argument("--samples", type=Path, default=SAMPLES)
    commands.add_parser("pending")
    for name in ("approve", "reject"):
        command = commands.add_parser(name)
        command.add_argument("incident_id")
        command.add_argument("--by", required=True)
        if name == "approve":
            command.add_argument("--action", choices=["rollback", "failover_db", "scale_up", "restart"])
    commands.add_parser("resolutions")
    args = parser.parse_args()
    if args.command == "run":
        run(args.samples)
    elif args.command == "pending":
        pending()
    elif args.command in ("approve", "reject"):
        answer(args.incident_id, args.command, args.by, getattr(args, "action", None))
    else:
        path = resolutions_file()
        for line in path.read_text().splitlines() if path.exists() else []:
            r = json.loads(line)
            print(f"{r['incident_id']} {r['service']:<13} {r['status']:<9} {r['action']:<11} {r['cause']}: {r['summary'][:70]}")


if __name__ == "__main__":
    main()
