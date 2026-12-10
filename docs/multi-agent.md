# Several agents: multi-agent patterns

One agent is one loop: instructions, tools, a scratchpad, a budget
([the agent loop](agent-harness.md)). A **multi-agent system** is several of those loops,
connected by code. Each agent has its own instructions, its own tools, possibly its own model,
and above all its own scratchpad. What makes it a "system" is how the runs are connected: who
starts which agent, with what input, and what comes back.

This chapter covers the common ways to connect them. Five of them are built on the harness of
the previous chapters, in [`foundations/multi_agent.py`](../foundations/multi_agent.py), and run
against the same checkout incident with the same small model.

## Why more than one agent

Splitting a task between agents gives you:

- **Smaller, focused contexts.** Each agent reads only what its part needs. Long scratchpads
  cost tokens and are read unevenly (see *lost in the middle* in the agent loop chapter); several
  short ones avoid both.
- **Different instructions, tools and models per role.** A specialist with one tool and a short
  prompt is easier to get right. A cheap model can do the easy parts.
- **Separate permissions.** An agent that reads logs doesn't need the tool that rolls back a
  deploy. Splitting by permission limits what a confused or manipulated agent can reach.
- **Parallel work.** Independent parts of a task can run at the same time.
- **An independent check.** A second agent can review the first one's answer.

It also costs:

- **More model calls.** Anthropic reported that its
  [multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)
  used about 15 times the tokens of a chat, and agents in general about 4 times. In that case it
  paid off: the multi-agent version beat a single agent by 90.2% on Anthropic's internal research
  evaluation.
- **Lost context.** Each agent sees only what it is handed. Cognition's
  [*Don't Build Multi-Agents*](https://cognition.ai/blog/dont-build-multi-agents) (2025) argued
  that sub-agents working on parts of one task make conflicting decisions, because none of them
  sees the others' work. Its [2026 follow-up](https://cognition.ai/blog/multi-agents-working)
  found that what works is narrower: several agents can contribute, as long as changes are made
  by one of them.
- **Harder debugging.** A wrong answer can come from any agent, or from what was lost between
  two of them. You need one trace across all of them.

The usual advice follows: **start with one agent**, and split when there is a clear reason:
independent subtasks, different permissions, or a check that must not share the answerer's
context.

## The patterns

The first question is *who decides the flow*: your code, or a model. When code decides, the
system is a **workflow** that happens to call agents. It is predictable and easy to test. When a
model decides, the system adapts to the task, and inherits the model's mistakes. Anthropic's
[*Building effective agents*](https://www.anthropic.com/engineering/building-effective-agents)
draws the same line, and names most of the patterns below.

| Pattern | Shape | Who decides the flow | Use when |
|---|---|---|---|
| **Pipeline** (prompt chaining) | agent A, then B, then C, in a fixed order | code | the steps are always the same: extract, check, reply |
| **Routing and handoff** | a router picks one agent, which takes over | a classifier, a rule, or a model | requests fall into clear kinds that need different handling |
| **Agent as a tool** (orchestrator–workers, supervisor) | a coordinator calls specialists through tools, and gets their results back | the coordinator model | the subtasks depend on the request and can't be listed in advance |
| **Hierarchy** | coordinators of coordinators | models, at each level | large tasks with groups of related subtasks |
| **Parallel** (sectioning, voting) | several agents at once, then a merge | code | independent subtasks; or the same task several times, to vote |
| **Evaluator–optimizer** (generator–critic) | one agent proposes, another accepts or sends it back with a reason | code, with the critic's verdict | there is a clear standard to check against |
| **Plan, then execute** | a planner writes the whole plan; code checks it and runs the steps | the planner, once; then code | the steps depend on the request, but can be decided before any of them runs |
| **Network** (peer handoffs, swarm) | any agent can hand the task to any other | the agents | open-ended conversations across many specialties; the hardest to bound |
| **Shared state** (blackboard) | agents read and write one shared store, and react to its changes | the store's contents | many contributors to one evolving result |
| **Event-driven** | agents connected by messages on topics, each reacting to events | the events | streams of work, across processes and teams |

The first and the last two need no new idea: a pipeline is code calling `run_agent` several
times, and shared state or events are a store or a queue between agents. The five in the middle
(without hierarchy, which is agent-as-a-tool twice) are where the loops connect in interesting
ways. Here they are on the harness.

```mermaid
flowchart TB
    subgraph T[agent as a tool]
        direction LR
        C1[coordinator] -->|ask_metrics| M1[metrics]
        C1 -->|ask_deploys| D1[deploys]
    end
    subgraph H[handoff]
        direction LR
        R2[router] -->|picks deploys| D2[deploys]
    end
    subgraph P[parallel]
        direction LR
        M3[metrics] --> S3[decider]
        D3[deploys] --> S3
    end
    subgraph E[evaluator-optimizer]
        direction LR
        S4[decider] -->|proposal| V4[reviewer]
        V4 -.->|revise, with a reason| S4
    end
    subgraph L[plan, then execute]
        direction LR
        P5[planner] -->|steps, checked in code| X5[metrics, then deploys] --> S5[decider]
    end
    T ~~~ H ~~~ P ~~~ E ~~~ L
```

## Building them on the harness

Each agent is the same loop, `run_agent`, with its own instructions, tools and answer check. Two
specialists each have one tool: `metrics` has `error_rate`, `deploys` has `recent_deploys`. They
answer with a one-sentence finding. `run` starts one agent on one question, with a fresh
scratchpad, and counts every model call against a budget shared by the whole system:

<!-- excerpt: ../foundations/multi_agent.py#System,run -->
```python
class System:
    """What the agents of one system share: how to get a model for an agent, and the budget."""

    def __init__(self, model_for: Callable[[Agent], Model], max_calls: int = 12):
        self.model_for, self.max_calls, self.calls = model_for, max_calls, 0
        self.lock = threading.Lock()

    def spend(self) -> None:
        with self.lock:
            self.calls += 1
            if self.calls > self.max_calls:
                raise StepLimit(f"the system used its budget of {self.max_calls} model calls")


def run(agent: Agent, question: str, system: System, depth: int = 0) -> dict:
    """One agent's run: its own scratchpad, starting from only the question it is given."""
    base = system.model_for(agent)

    def model(messages: list[Message]) -> Message:
        system.spend()
        reply = base(messages)
        show(agent.name, reply, depth)
        return reply

    answer, _ = run_agent(question, model, max_steps=4, tools=agent.tools, instructions=agent.instructions,
                          check=agent.check, require_tool=bool(agent.tools))
    return answer
```

**Agent as a tool.** The coordinator's tools are the specialists. Calling `ask_metrics` runs the
metrics agent, starting from only the question the coordinator wrote, and returns its finding as
the tool's result. The coordinator never sees the specialist's steps, only its answer:

<!-- excerpt: ../foundations/multi_agent.py#agent_as_tool -->
```python
def agent_as_tool(system: System) -> dict:
    """A coordinator calls specialists through tools. It sees their findings, never their steps."""
    def ask(specialist: Agent) -> Callable[[str], str]:
        return lambda question: run(specialist, question, system, depth=1)["finding"]

    coordinator = Agent(
        "coordinator",
        "You coordinate an incident. You can't see metrics or deploys yourself: ask the specialists with "
        f"ask_metrics and ask_deploys.\nWhen you know the cause: {DECISION}",
        {"ask_metrics": ask(METRICS), "ask_deploys": ask(DEPLOYS)},
        [ask_schema("ask_metrics", "Ask the metrics specialist a question about error rates."),
         ask_schema("ask_deploys", "Ask the deploys specialist a question about recent deploys.")])
    return run(coordinator, QUESTION, system)
```

**Handoff, parallel, and evaluator–optimizer.** Here code decides the flow. In a handoff, the
router's run ends when it has chosen; in parallel, both specialists run at once and a decider
merges their findings; in evaluator–optimizer, a reviewer sends the decision back with a reason,
for a fixed number of rounds:

<!-- excerpt: ../foundations/multi_agent.py#handoff,parallel,evaluator_optimizer -->
```python
def handoff(system: System) -> dict:
    """A router picks one specialist, and hands the question over. The router's part ends there."""
    route = run(ROUTER, QUESTION, system)["handoff"]
    return run({"metrics": METRICS, "deploys": DEPLOYS}[route], QUESTION, system, depth=1)


def parallel(system: System) -> dict:
    """Every specialist works on the same question at once; a decider merges their findings."""
    with ThreadPoolExecutor() as pool:
        findings = list(pool.map(lambda agent: run(agent, QUESTION, system, depth=1)["finding"], [METRICS, DEPLOYS]))
    return run(SYNTHESIZER, findings_text(findings), system)


def evaluator_optimizer(system: System, rounds: int = 2) -> dict:
    """A decider proposes, a reviewer accepts or sends it back with a reason, up to `rounds` times."""
    findings = [run(agent, QUESTION, system, depth=1)["finding"] for agent in (METRICS, DEPLOYS)]
    feedback = ""
    for _ in range(rounds):
        decision = run(SYNTHESIZER, findings_text(findings, feedback), system)
        review = run(REVIEWER, f"{findings_text(findings)}\nProposed decision: {json.dumps(decision)}", system)
        if review["verdict"] == "accept":
            return decision
        feedback = review["feedback"]
    return {**decision, "unreviewed": True}  # out of rounds: say so, don't pretend it passed
```

**Plan, then execute.** A planner writes the whole plan before anything runs; `check_plan` rejects
unknown steps and long plans in code; then code runs the steps and a decider merges the findings.
The plan can be shown to a person, and approved, before a single tool runs. The price is that it
can't change halfway, when a step finds something unexpected:

<!-- excerpt: ../foundations/multi_agent.py#check_plan,plan_then_execute -->
```python
def check_plan(content: str) -> dict:
    """A plan is checked before anything runs: known steps only, and a bounded number of them."""
    try:
        plan = json.loads(content.strip().strip("`").removeprefix("json").strip())
    except json.JSONDecodeError:
        raise ValueError("the reply is not a JSON object") from None
    if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list) or not plan["steps"]:
        raise ValueError('reply with only a JSON object: {"steps": [...]}')
    unknown = [step for step in plan["steps"] if step not in SPECIALISTS]
    if unknown:
        raise ValueError(f"unknown steps {unknown}: use only {sorted(SPECIALISTS)}")
    if len(plan["steps"]) > 4:
        raise ValueError("at most 4 steps")
    return plan


def plan_then_execute(system: System) -> dict:
    """A planner writes the whole plan first; code checks it and runs it, then a decider merges.
    The plan can be read, and approved, before anything runs; it can't change along the way."""
    plan = run(PLANNER, QUESTION, system)["steps"]
    findings = [run(SPECIALISTS[step], QUESTION, system, depth=1)["finding"] for step in plan]
    return run(SYNTHESIZER, findings_text(findings), system)
```

## Run it

```bash
MODEL=scripted python3 foundations/multi_agent.py   # offline: every pattern reaching the right answer
python3 foundations/multi_agent.py                  # the real model
uvx pytest foundations/                             # includes the multi-agent tests
```

The scripted run shows each pattern working as designed. In the agent-as-a-tool run, the
indented lines are the specialists' own steps, which the coordinator never sees:

```text
=== agent as a tool
coordinator calls ask_metrics({"question": "What is checkout's error rate?"})
    metrics     calls error_rate({"service": "checkout"})
    metrics     answers {"finding": "error_rate says 12.0% of checkout requests failed in the last 15 minutes"}
coordinator calls ask_deploys({"question": "Was checkout deployed around 14:00?"})
    deploys     calls recent_deploys({"service": "checkout"})
    deploys     answers {"finding": "recent_deploys says v2.4.1 at 14:02 lowered the payment client timeout from 30s to 3s"}
coordinator answers {"cause": "v2.4.1 lowered the payment timeout to 3s", "action": "rollback"}
--> {'cause': 'v2.4.1 lowered the payment timeout to 3s', 'action': 'rollback'}  (7 model calls)
```

## What the real model did

One run of each pattern with `qwen3:1.7b` (9 seconds in total on a GTX 1080). None reached the
right answer, a rollback, and each failed in a way that belongs to its pattern.

**Agent as a tool: the coordinator asked one specialist.**

```text
coordinator calls ask_metrics({"question":"What is the error rate for checkout failures around 14:00?"})
    metrics     calls error_rate({"service":"checkout"})
    metrics     answers {"finding": "12.0% of requests failing in the last 15 minutes"}
coordinator answers The error rate for checkout failures around 14:00 is 12.0%. [...] We should investigate further [...]
coordinator answers {"cause": "The error rate for checkout failures around 14:00 is 12.0%. [...]", "action": "escalate"}
--> 5 model calls
```

The same mistake as the single agent in the agent loop chapter, which stopped after one tool:
splitting the work doesn't give the coordinator better judgment about what to ask. Its first
answer was plain text, refused by the check, so it took one more call.

**Handoff: the router picked the wrong specialist.**

```text
router      answers {"handoff": "metrics"}
    metrics     calls error_rate({"service":"checkout"})
    metrics     answers {"finding": "Checkout has a 12.0% error rate, indicating some issues with the service."}
--> 3 model calls
```

Everything after a handoff depends on one classification, and the deploy information was in the
other branch. A routing mistake can't be recovered downstream, so routes are a good place for a
rule in code where one exists (as [LangGraph lesson 7](../langgraph/docs/07-human-in-the-loop.md)
does for the clear cases).

**Parallel: a summary inverted the fact.**

```text
    metrics     calls error_rate({"service":"checkout"})
    deploys     calls recent_deploys({"service":"checkout"})
    metrics     answers {"finding": "Checkout has a 12.0% error rate, indicating some issues with the service."}
    deploys     answers {"finding": "The payment client timeout has been reduced from 30 seconds to 3 seconds to address the failing checkout issue."}
decider     answers {"cause": "The payment client timeout was reduced to 3 seconds to address the failing checkout issue, leading to increased error rates.", "action": "escalate"}
--> 6 model calls
```

Both specialists found the facts. But the deploys agent rewrote the deploy as a *fix* for the
failures ("to address the failing checkout issue"), which the tool never said, and the decider,
which sees only findings, reasoned from that. This is the cost of passing summaries between
agents: each hand-over can lose or change meaning, and the receiver can't check against the
source. The instructions asked the specialists to quote the tool result, and they didn't. A
finding that carries the raw observation next to the summary, checked in code, would have kept
the fact intact.

**Evaluator–optimizer: the reviewer overruled the right answer.**

```text
decider     answers {"cause": "The payment client timeout was reduced to 3 seconds [...]", "action": "rollback"}
reviewer    answers {"verdict": "revise", "feedback": "[...] reducing the timeout to 3 seconds may not be the correct fix [...] The cause is more likely related to system instability or client-side issues [...]"}
decider     answers {"cause": "System instability or client-side issues are likely causing the checkout failures [...]", "action": "escalate"}
reviewer    answers {"verdict": "accept", "feedback": "[...]"}
--> 9 model calls
```

The decider got it right first. The reviewer, the same small model with no better information,
rejected it with a made-up cause, and the decider complied. A critic is only as good as its
judgment: a reviewer must be checked against people before its verdicts are trusted, which is
what [the evaluation chapters](evaluation/02-error-analysis.md) do with an LLM judge.

**Plan, then execute: the right plan, the same distortion.** The planner asked for both
specialists, in all three runs, which is what the coordinator in "agent as a tool" failed to do:

```text
planner     answers {"steps": ["deploys", "metrics"]}
    deploys     calls recent_deploys({"service":"checkout"})
    deploys     answers {"finding": "Checkout has been failing since about 14:00, and the payment client timeout has been lowered from 30 seconds to 3 seconds to address the issue."}
    metrics     calls error_rate({"service":"checkout"})
    metrics     answers {"finding": "Checkout has a 12.0% error rate, indicating some issues with the service."}
decider     answers {"cause": "The payment client timeout was lowered to 3 seconds to address checkout failures, leading to increased error rates.", "action": "escalate"}
--> 7 model calls
```

Then the deploys specialist turned the deploy into a fix again, as in the parallel run, and the
decider escalated. A better plan decides what gets asked; it can't fix what a step reports.

Five patterns, five failures, and none of them was the loop's fault. The patterns decide where
information flows, and so where it can be dropped, distorted or overruled.

## Long tasks: a plan in the scratchpad

The patterns above finish in a few steps. Agents that work for hundreds of steps, such as coding
agents that change a repository, keep a **plan** as part of their own scratchpad
([the agent loop](agent-harness.md#the-scratchpad-and-keeping-it-within-the-context)):

- **The plan is structured, and updated as work proceeds.** A todo list with a status per item
  (pending, in progress, done), rewritten by the model through a tool, rather than prose it has to
  remember. Code can then show it, check it, and tell when the task is finished.
- **The plan sits where the model reads best.** In a long context, the middle is read worst
  (*lost in the middle*). Harnesses re-send the current plan near the end of the context, or after
  each compaction, so it survives when old steps are summarised away.
- **The plan outlives the context.** Written to a file, it is what a fresh context starts from when
  the old one is full, or when work resumes the next day.
- **Each item has a budget.** A step or token budget per item, not only per run, stops one stuck
  item from spending the whole budget.
- **Replanning is a step.** When a step finds something unexpected, the agent updates the plan
  explicitly, which is the flexibility "plan, then execute" gave up, and the place to ask a person
  when the change is large.

The plan doesn't make the model's judgment better, as the run above showed. It makes the work
visible, checkable and resumable, which is what a long task needs most.

## What passes between agents

The connection between two agents is an interface, and it deserves the care of any other:

- **The input.** A specialist starts from what it is given, not from the conversation. Here the
  coordinator wrote the sub-question; what it leaves out, the specialist never knows.
- **The output.** A free-text summary loses and changes meaning (the parallel run above). A
  structured result with the evidence in it (the tool output, the ids it is based on) can be
  checked in code before the next agent reads it.
- **Trust.** Another agent's output is input you didn't write. If one agent read a log line with
  injected instructions, its summary can carry them to the next one. Pass it as data, labelled
  as such, as `findings_text` does, and never into another agent's instructions
  ([untrusted input](production/02-untrusted-input.md)).
- **The budget.** Agents that call agents can loop. One budget for the whole system (`System`
  above) stops it; a budget per agent does not.
- **The transport.** In one process, a function call. Across processes, a queue or a topic, as
  in [the pipeline](pipeline.md), where three stages built with three frameworks exchange
  messages through Kafka. Across organisations, protocols: [MCP](https://modelcontextprotocol.io)
  gives an agent tools ([shared tools](production/07-shared-tools.md)), and
  [A2A](https://a2a-protocol.org), the Agent2Agent protocol, now at the Linux Foundation, lets
  one agent hand a task to another agent it doesn't host.

## In the frameworks

Each framework offers some of these patterns directly. The lessons:

| Pattern | PydanticAI | LangGraph | Flink Agents |
|---|---|---|---|
| Pipeline | your code calls agents in order ([9](../pydantic-ai/docs/09-extraction.md), [14](../pydantic-ai/docs/14-long-term-memory.md)) | nodes and edges ([1](../langgraph/docs/01-graph-basics.md)), the capstone ([15](../langgraph/docs/15-incident-response.md)) | actions chained by events ([6](../flink-agents/docs/06-events-and-branching.md)) |
| Routing and handoff | classify, then hand off ([10](../pydantic-ai/docs/10-routing.md)) | conditional edges ([5](../langgraph/docs/05-routing.md)), a rule first ([7](../langgraph/docs/07-human-in-the-loop.md)) | trigger conditions on event attributes ([6](../flink-agents/docs/06-events-and-branching.md)) |
| Agent as a tool, supervisor | an agent inside a tool, one usage limit for both ([7](../pydantic-ai/docs/07-multi-agent.md)) | subgraphs and a supervisor ([12](../langgraph/docs/12-subgraphs-and-supervisor.md)) | not covered |
| Parallel | `asyncio.gather` over agents (not a lesson) | `Send` fan-out and a reducer ([11](../langgraph/docs/11-fan-out.md)) | one agent per key, many keys at once ([10](../flink-agents/docs/10-datastream-and-windows.md)) |
| Evaluator–optimizer | an output validator that sends the answer back ([5](../pydantic-ai/docs/05-retries-and-validation.md)); an LLM judge offline ([16](../pydantic-ai/docs/16-evals.md)) | a loop edge back to the generating node | not covered |
| Plan, then execute | a structured-output agent writes the plan, your code runs it (not a lesson) | a planner node, then `Send` per step ([11](../langgraph/docs/11-fan-out.md)) | not covered |
| Event-driven, across systems | | | agents on Kafka topics; [the pipeline](pipeline.md) connects all three |

[What each framework provides](frameworks.md) compares the rest.

## Try it

- In `agent_as_tool`, add to the coordinator's instructions that it must ask both specialists.
  Does the real model follow it? Then enforce it in code instead: refuse the coordinator's answer
  until both tools have been called, as the harness does for "tools first".
- Make the specialists' finding carry the tool output (`{"finding": ..., "evidence": ...}`), and
  check in code that the evidence is a real tool result. Does the parallel run still invert the
  deploy?
- Replace the router with a rule: any question that mentions a time goes to `deploys` first.
- Give the reviewer the raw tool outputs instead of the findings. Does it still overrule the
  rollback?
- Set `System(..., max_calls=4)` and run the evaluator–optimizer: which agent hits the budget?
