---
title: "Lesson 7: Human in the loop"
description: "interrupt() pauses a run for as long as it takes; Command(resume=...) continues it."
order: 7
---

# Lesson 7: Human in the loop

**Goal:** stop before an action that changes a system, and continue when a person answers,
minutes or days later, from another process.
**File:** [`lessons/l07_human_in_the_loop.py`](../lessons/l07_human_in_the_loop.py)

## The idea

`interrupt(payload)` inside a node saves the thread and ends the run, returning
`{"__interrupt__": [Interrupt(value=payload)]}` to the caller. Nothing runs or waits in memory:
the thread is a row in the checkpoint database. Later,
`graph.invoke(Command(resume=answer), config)` reruns the node, and this time
`interrupt()` returns `answer`.

The crucial detail: **the interrupted node reruns from its first line.** Anything before
`interrupt()` happens twice.

## The code

<!-- excerpt: ../lessons/l07_human_in_the_loop.py#approve,act -->
```python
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
```

The graph is lesson 5's, with every plan going through `approve`. Listing what waits for a
human is a query on the checkpoints:

<!-- excerpt: ../lessons/l07_human_in_the_loop.py#pending -->
```python
def pending(graph) -> None:
    for incident in load_incidents():
        snapshot = graph.get_state(config_for(incident.incident_id))
        for task in snapshot.tasks:
            for paused in task.interrupts:
                print(f"{incident.incident_id}: waiting in {task.name!r}: {paused.value['proposed']}")
```

## Run it

`uv run python -m lessons.l07_human_in_the_loop` runs each command in a new process:

```text
$ start
   [pid 45657] approve node starts
INC-67985d22: paused, proposes rollback on orders
INC-5bac1d21: finished: no approval needed (escalate)
INC-5fcf7015: finished: no approval needed (escalate)
$ pending
INC-67985d22: waiting in 'approve': {'action': 'rollback', 'target': 'orders', 'rationale': 'last deploy'}
$ resume INC-67985d22 restart
   [pid 45677] approve node starts
   >>> EXECUTED restart on orders (key INC-67985d22:restart)
INC-67985d22: edited to restart, executed
$ resume INC-67985d22 approve
INC-67985d22: edited to restart, executed
$ start
   [pid 45688] approve node starts
INC-67985d22: paused, proposes rollback on orders
...
$ resume INC-67985d22 reject
   [pid 45719] approve node starts
INC-67985d22: rejected by a human
```

The line "approve node starts" prints in the process that paused (45657) *and* in the one that
resumed (45677): the node ran twice. A second answer to a thread that's already finished
does nothing: `invoke` returns the final state again, and nothing executes.

## What can go wrong

- **Side effects before `interrupt()`.** Here it's a print. If it were "post to Slack" or
  "page the on-call", it would happen on every resume. Put them after the interrupt, or in
  their own node.
- **Several `interrupt()` calls in one node** are matched to resume values by order. If the
  order changes between runs (a condition that differs), the answers go to the wrong
  question. Keep one interrupt per node.
- **Nobody answers.** A paused thread waits forever: there's no timeout. Something has to
  list old interrupts and escalate them. The `pending` query above is the start of that.

## In the other frameworks

- **PydanticAI** ([lesson 12](../../pydantic-ai/docs/12-tool-permissions.md)): a tool marked
  as needing approval ends the run with `DeferredToolRequests`. You store the messages and
  resume with `DeferredToolResults`, which works, but storing the paused state is up to you.
- **Flink Agents**: a run can't wait for a human. Each key's runs are processed one at a
  time, so a paused run would block every later event of that key. Write the proposal to a
  topic and let a workflow (like this one) handle approvals. That's the pipeline in this repo.

**Next:** [Lesson 8: Time travel](08-time-travel.md)
