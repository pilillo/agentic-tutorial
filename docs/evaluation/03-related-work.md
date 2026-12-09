# Related work: tools and research on evaluating agents

The previous two chapters build evaluation from scratch: traces in a file, labels by hand, a judge
written as a rubric. That is how it should start, because the criteria come from your own agent's
failures. As the dataset grows, tools take over the routine work: storing traces, queueing them
for review, running judges, tracking pass rates across versions. This chapter maps those tools
and the research behind the method. It reflects December 2026. The field changes fast, so check
each tool's own documentation before you choose.

## The method: error analysis first

The method of [the previous chapter](02-error-analysis.md) follows the evals guide by Hamel
Husain and Shreya Shankar ([AI Evals FAQ](https://hamel.dev/blog/posts/evals-faq/)). It starts
from error analysis:

1. read about a hundred real traces, writing a note on each (open coding)
2. group the notes into failure modes (axial coding) and count them
3. write evals for the most frequent and severe modes, with binary pass/fail verdicts and one
   judge per failure mode
4. check each judge against human labels (true positive and true negative rates), on data the
   judge's prompt wasn't tuned on

([Why error analysis matters](https://hamel.dev/blog/posts/evals-faq/why-is-error-analysis-so-important-in-llm-evals-and-how-is-it-performed.html),
[The Pragmatic Engineer on evals](https://newsletter.pragmaticengineer.com/p/evals)). The authors
call these sharp opinions about what works in most cases, not laws.

Research behind the parts of the method:

| Topic | Work | What it found or proposes |
|---|---|---|
| Who checks the judge | Shankar et al., *Who Validates the Validators?* (EvalGen, UIST 2024) | practitioners' evaluation criteria shift as they grade outputs ("criteria drift"), so judges need aligning with human grading, and again over time |
| Judges in general | Zheng et al., *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena* (2023) | strong models agree with human preferences about as often as humans agree with each other, with known biases: position, verbosity, self-preference |
| Rubric judges | Liu et al., *G-Eval* (2023) | an LLM judge with a rubric and generated evaluation steps; `pydantic_evals` ships a `GEval` evaluator |
| Building a taxonomy | [ErrorMap and ErrorAtlas](https://arxiv.org/html/2601.15812v2) (IBM, 2026) | an LLM turns raw failures into a structured, readable failure taxonomy: help for the grouping step, not a replacement for reading |

The [previous chapter](02-error-analysis.md) shows the judge-checking step paying off. The
first judge read an injected instruction in a log line as a fact. Only the comparison with human
labels exposed this.

## Agent–user alignment: does the agent do what the user needed?

Grading single answers, as in the previous chapter, shows whether each reply is right. Whether
the agent serves the user over a whole conversation is a different question. Does it reach the
user's goal, stay inside its role and follow its policies when the user pushes? Two approaches
measure it.

**Benchmarks with simulated users.** [τ-bench](https://arxiv.org/pdf/2406.12045)
([code](https://github.com/sierra-research/tau-bench)) runs customer-service agents against a
language model playing the user, with a scenario and instructions, over several turns. It scores
the outcome, not the wording: the database state at the end is compared with the goal state, so
an agent that sounds helpful but changes the wrong booking fails. Its successor
[τ²-bench](https://github.com/sierra-research/tau2-bench) adds "dual control": the simulated
user also acts on a shared environment with tools. The newer releases also evaluate voice
([Arize's summary](https://arize.com/glossary/tau-bench/)).

**User simulation in agent frameworks.**
- [Google ADK](https://developers.googleblog.com/announcing-user-simulation-in-adk-evaluation/)
  generates the user's side of a conversation from a goal (a `ConversationScenario`) and stops
  at a turn budget.
- [AWS Strands Evals](https://aws.amazon.com/blogs/machine-learning/simulate-realistic-users-to-evaluate-multi-turn-ai-agents-in-strands-evals)
  has an `ActorSimulator` with personas and goal tracking: the simulated user ends the
  conversation when the goal is met, or when it decides the agent can't meet it.
- [Microsoft's multi-turn guidance](https://learn.microsoft.com/fi-fi/plugins/evaluation-multi-turn)
  names two conversation-level metrics: *conversation completeness* (was the user's goal
  reached) and *role adherence* (did the agent stay in its scope).

**The caveat: simulated users aren't users.** [SimulatorArena](https://arxiv.org/pdf/2510.05444)
notes there was no benchmark for whether simulators are good proxies for human evaluation.
[*Lost in Simulation*](https://arxiv.org/pdf/2601.17087) (2026) finds LLM-simulated users
unreliable proxies for human users in agentic evaluations. The simulator's model, prompt and
settings change how cooperative or persistent the "user" is. So pin them, and treat a benchmark
score as evidence about that benchmark's domains. Check your own conversations, tools and
policies before drawing production conclusions.

For the on-call assistant, alignment would mean checking with the engineers whether its answers
helped resolve incidents. That is the delayed ground truth of
[Evaluating agents nobody talks to](../production/06-evals.md): user feedback and outcomes,
joined to traces after the fact.

## Open-source evaluation libraries

| Library | What it is for |
|---|---|
| [`pydantic_evals`](https://github.com/pydantic/pydantic-ai) | datasets of cases, evaluators (`LLMJudge`, `GEval`, `ConfusionMatrixEvaluator`, trajectory checks such as `ToolCorrectness`, `MaxToolCalls`), reports. Used in [PydanticAI lesson 16](../../pydantic-ai/docs/16-evals.md) and in this part |
| [Inspect](https://inspect.aisi.org.uk/) | the UK AI Security Institute's evaluation framework, with built-in components for prompting and tool use; widely used for safety and capability evals |
| [DeepEval](https://github.com/confident-ai/deepeval) | a pytest-style library with many ready-made metrics, including LLM-judged ones, and integrations with agent frameworks |
| [Ragas](https://github.com/explodinggradients/ragas) | retrieval-augmented generation: generated test sets and LLM-assisted metrics such as faithfulness. Less suited to multi-turn tool-using agents |
| [promptfoo](https://github.com/promptfoo/promptfoo) | prompt and model comparison from a config file, with caching, concurrency and user-defined scoring; also used for red-teaming |
| [τ-bench / τ²-bench](https://github.com/sierra-research/tau2-bench) | simulated-user benchmarks, above |

A library runs evaluations in code. It doesn't store traces or give reviewers an interface. That's the
platforms' job.

## Observability and evaluation platforms

Most platforms combine the two halves of this part: traces in, then judges, human review queues
and pass rates over them. The 2026 comparisons below are mostly written by vendors of one of
the tools ([Arize](https://arize.com/llm-evaluation-platforms-top-frameworks),
[Comet](https://www.comet.com/site/blog/ai-observability-tools/),
[MLflow](https://mlflow.org/articles/tags/llm-monitoring-tools-2026/)), so read their rankings
with that in mind.

| Platform | Open source | Notes from the comparisons |
|---|---|---|
| [Langfuse](https://langfuse.com) | yes, self-hostable | traces, scores from LLM judges, annotation queues or user feedback attached to traces |
| [Arize Phoenix](https://github.com/Arize-ai/phoenix) | yes | tracing and evals, with faithfulness, hallucination and retrieval evaluation; Arize AX is the enterprise product |
| [Opik](https://github.com/comet-ml/opik) (Comet) | yes | lighter-weight tracing and evaluation, free-first |
| [MLflow](https://mlflow.org) | yes | tracing and GenAI evaluation inside the MLflow platform |
| [LangSmith](https://www.langchain.com/langsmith) | no | LangChain's platform: tracing, LLM-as-judge evaluation, datasets; the natural fit for LangGraph |
| [Logfire](https://pydantic.dev/logfire) | SDK yes, service no | Pydantic's OpenTelemetry service; one call instruments PydanticAI ([production 5](../production/05-observability-and-cost.md)) |
| [Braintrust](https://www.braintrust.dev) | no | links production traces to the evaluation workflow |
| Datadog LLM Observability, Galileo, Fiddler | no | LLM monitoring inside broader observability or ML-quality products |

**Choosing.** If your traces already follow OpenTelemetry's GenAI conventions (PydanticAI's do,
see [Observing an agent](01-observability.md)), the platform choice is reversible: the
same spans can go to another backend by changing the exporter. Evaluate on one real workflow
before committing. Agent evaluation also has to judge the path, not only the answer: a correct
final answer can come from a bad trajectory, and trajectory evaluation looks at the tools,
handoffs, retries and stopping
([Arize](https://arize.com/resources/llm-and-agent-evaluation-platforms/)).

## How this book's method relates

| Step | This book | With tools |
|---|---|---|
| Traces | OpenTelemetry spans to a JSONL file ([lesson 18](01-observability.md)) | the same spans exported to a platform |
| Error analysis | a person reads `review` output and writes `oncall_labels.jsonl` | annotation queues in a platform |
| Failure taxonomy | `FAILURE_MODES`, counted by `taxonomy` | the same counts, or an LLM-assisted grouping (ErrorMap) as a first draft |
| Binary criteria and judge | three `LLMJudge` rubrics on `qwen3:8b` | the platform's judges, or the same `pydantic_evals` code in CI |
| Judge validation | agreement, TPR and TNR against the labels | the same, on a held-out sample; EvalGen-style alignment |
| Pass rates and iteration | `judge improved` against the baseline | dashboards of pass rates per agent version |
| User alignment | delayed ground truth ([production 6](../production/06-evals.md)) | simulated users (τ-bench, ADK, Strands), user feedback scores |
