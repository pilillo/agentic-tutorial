# Do you need an agent?

The previous chapter built an agent: a model choosing its next step in a loop. It is the most
flexible way to use a model, and the least predictable. The other chapters of this part say *how*
to run agents: with approval and sandboxes, several at once, in a system. This one asks
*whether*: for a given task, how much of the work should a model decide at all?

The book's runs keep giving the same answer. **The parts that held were decided in code; the
parts that went wrong were left to the model.** The most reliable designs were rules in code, with
the model choosing among a few options where a rule couldn't. That is this book's main finding,
and it argues for using as little agent as the task allows.

## A ladder of options

From the cheapest and most predictable to the most flexible:

| Option | Who decides the steps | Example in this book |
|---|---|---|
| **Plain code or rules** | your code | the Flink job drops `INFO` lines before any agent sees them ([Flink 10](../flink-agents/docs/10-datastream-and-windows.md)); a rule escalates a database outage it recognises ([LangGraph 7](../langgraph/docs/07-human-in-the-loop.md)) |
| **One model call** | your code; the model fills in one answer | extract typed data from an email ([PydanticAI 9](../pydantic-ai/docs/09-extraction.md)); label a log line `alert` or `noise` |
| **A fixed workflow** | your code; several model calls in a fixed order | the incident workflow: gather context, diagnose, propose, wait for approval, act ([LangGraph 15](../langgraph/docs/15-incident-response.md)) |
| **A router** | a model picks one of a few branches; code does the rest | classify, then hand off ([LangGraph 5](../langgraph/docs/05-routing.md), [PydanticAI 10](../pydantic-ai/docs/10-routing.md)) |
| **An open agent loop** | the model, at every step | [the agent loop](agent-harness.md); the on-call assistant ([PydanticAI 17](../pydantic-ai/docs/17-oncall.md)) |

Each step up the ladder buys flexibility, and pays for it:

| Cost | Plain code | One call | Fixed workflow | Router | Agent loop |
|---|---|---|---|---|---|
| **Reliability** | as good as the rule | one decision can be wrong | several, each checkable | one decision steers everything after it | every step can go wrong, and errors compound |
| **Latency and cost per run** | microseconds, free | one call | a fixed number of calls | one call plus the branch | unknown in advance: bounded only by the budget |
| **Testability** | unit tests | an eval set for one decision | each step on its own | the routing decision, then each branch | whole runs, statistically |
| **Reproducibility** | exact | close, not exact | per step | per decision | runs differ in path as well as answer |

A useful habit: start one rung lower than you think you need, and move up only when a measured
failure shows the rung can't do the task.

## When an agent fits

An open loop is worth its costs when:

- **the steps can't be known in advance.** Which tools to call depends on what earlier calls
  returned, as in an investigation or a question about records.
- **the task is worth seconds and cents per run.** A person asking a question can wait for a few
  model calls; a stream of thousands of events per second can't.
- **a wrong answer can be caught or undone.** A person reads it, a check rejects it, or the action
  can be reversed.
- **the output can be checked.** Against records, ids, a schema, a test, or a person. An agent
  whose output nobody and nothing checks fails silently.

## When it doesn't

Use less agent, or none, when:

- **a rule or a classifier already decides the case.** The injected log line in the sample data
  fooled the model whenever only the model decided, and never when a rule ran first
  ([what the runs showed](frameworks.md#what-the-runs-showed)).
- **latency or cost per event is tight.** Filtering before the model is the cheapest fix there is:
  with 1 event in 500 reaching the model, a week of 2,000 events per second is still billions of
  tokens ([replay and backfill](production/01-change-and-replay.md#replay-and-backfill)).
- **results must be exactly reproducible or auditable.** A model gives different answers on
  different runs, and an agent can take a different path, too.
- **actions are irreversible and nobody reviews them.** Then a person approves them
  ([controlling what an agent may do](agent-control.md)), or code decides them.

And whatever the rung: **a schema checks the shape of an answer, not whether it is true.** The
agent loop's first real run returned valid JSON about an error rate it had never checked
([the agent loop](agent-harness.md#what-the-real-model-did)). Moving down the ladder doesn't remove
the need to check what a model says; it reduces how much of it there is to check.

## The book's evidence

The findings this chapter rests on, where they were measured:

- **Rules held where the model didn't**, in the three-framework pipeline: everything a person or a
  system relied on was decided or checked in code ([the pipeline](pipeline.md)).
- **A rule in front of the model** stopped the prompt injection every time, and made approval
  independent of the model ([LangGraph 5](../langgraph/docs/05-routing.md),
  [LangGraph 7](../langgraph/docs/07-human-in-the-loop.md)).
- **Schema-valid output was often wrong** in all three frameworks
  ([what the runs showed](frameworks.md#what-the-runs-showed)).
- **Every multi-agent pattern failed in its own way** on a small model, from a wrong route to a
  reviewer that overruled the right answer ([several agents](multi-agent.md#what-the-real-model-did)).
- **The evaluation** found the on-call assistant fully right on about a third of the questions
  after four rounds of fixes ([Evaluating agents](evaluation/02-error-analysis.md)).

All of these come from a small local model (`qwen3:1.7b`). A stronger model makes fewer mistakes
at each rung; it doesn't change which rung a task needs, or the cost of each step up.

## A checklist

Before building an agent, answer these:

1. Can a rule decide some of the cases? Put it first, and send only the rest to a model.
2. Can the task be one model call with a checked output? Then don't loop.
3. Are the steps always the same? Then write the workflow, and let models fill in single steps.
4. Is it a choice among a few known options? Then route, with the options fixed in code.
5. Only if the steps truly depend on what the model finds: an agent loop, with a step budget, a
   check on the answer, and approval for anything it can't undo.
6. Whatever you choose: how will you know it works? Write the evaluation cases before the agent.
