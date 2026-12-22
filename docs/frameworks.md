# What each framework provides

This repository implements one pipeline with three frameworks, and teaches each framework
component by component:

| | [PydanticAI](../pydantic-ai/README.md) | [LangGraph](../langgraph/README.md) | [Flink Agents](../flink-agents/README.md) |
|---|---|---|---|
| Lessons | [17](../pydantic-ai/docs/index.md) | [14 + capstone](../langgraph/docs/index.md) | [14](../flink-agents/docs/index.md) + the log-triage apps |
| Role in the [pipeline](pipeline.md) | on-call assistant: one question, one answer | incident response: diagnose, wait for approval, act | log triage: every event of a stream |
| Tested with | `pydantic-ai` 2.79 | `langgraph` 1.3.0, `langchain` 1.5 | `flink-agents` 0.4.0, Flink 2.3.0 |

This page lines up the same concept across the three, with the lesson that shows it. Each
lesson page ends with an "In the other frameworks" section; this is the overview.
[Agent architectures](architecture.md) explains the underlying difference (stateless library vs
checkpointed graph vs stream), and [Running agents in production](production-concerns.md)
covers what none of them solves.

## The same concept, three ways

| Concept | PydanticAI | LangGraph | Flink Agents |
|---|---|---|---|
| **The unit you write** | an `Agent`: model + instructions + tools; the loop is built in ([1](../pydantic-ai/docs/01-hello-agent.md)) | a `StateGraph`: state, nodes, edges ([1](../langgraph/docs/01-graph-basics.md)) | an `Agent` class or `agent.yaml`: actions triggered by events ([1](../flink-agents/docs/01-workflow-agent.md), [14](../flink-agents/docs/14-yaml-python-java.md)) |
| **What starts a run** | your code calls `agent.run()` | your code calls `graph.invoke()` with a thread id | a record arrives on the stream; runs per key are serialized |
| **Calling a model** | inside the loop | a node calls a LangChain chat model ([3](../langgraph/docs/03-llm-structured.md)) | a `ChatRequestEvent` handled by a built-in action, or `await ctx.chat()` ([2](../flink-agents/docs/02-chat-models-and-prompts.md), [3](../flink-agents/docs/03-structured-output.md)) |
| **Structured output** | `output_type=`, validators, retries with the error ([2](../pydantic-ai/docs/02-structured-output.md), [5](../pydantic-ai/docs/05-retries-and-validation.md)) | `with_structured_output` ([3](../langgraph/docs/03-llm-structured.md)) | `OutputSchema`; with Ollama, two calls ([3](../flink-agents/docs/03-structured-output.md)) |
| **Tools** | `@agent.tool`; argument errors go back to the model ([3](../pydantic-ai/docs/03-tools.md)) | `bind_tools` + `ToolNode`, or `create_agent` ([4](../langgraph/docs/04-tools.md)) | `@tool` + built-in tool action; the model only hears "execute failed" ([4](../flink-agents/docs/04-tools.md)) |
| **Prebuilt agent** | every `Agent` | `langchain.agents.create_agent` ([4](../langgraph/docs/04-tools.md)) | `ReActAgent` ([5](../flink-agents/docs/05-react-agent.md)) |
| **Routing / branching** | output union + `match` in your code ([10](../pydantic-ai/docs/10-routing.md)) | conditional edges, `Command` ([5](../langgraph/docs/05-routing.md)) | custom events + CEL trigger conditions ([6](../flink-agents/docs/06-events-and-branching.md)) |
| **Memory within a run** | the message history | the graph state, with reducers ([2](../langgraph/docs/02-state-and-reducers.md)) | sensory memory ([7](../flink-agents/docs/07-memory.md)) |
| **Memory across runs** | `message_history` you store ([6](../pydantic-ai/docs/06-chat-and-streaming.md), [13](../pydantic-ai/docs/13-short-term-memory.md)) | the thread's checkpoints ([6](../langgraph/docs/06-checkpointers.md)) | short-term memory = Flink keyed state ([7](../flink-agents/docs/07-memory.md)) |
| **Long-term / shared memory** | your store, injected as instructions ([14](../pydantic-ai/docs/14-long-term-memory.md)) | the `Store` ([10](../langgraph/docs/10-long-term-memory.md)) | long-term memory (Mem0), per job and key ([7](../flink-agents/docs/07-memory.md#long-term-memory)); shared knowledge in vector stores ([8](../flink-agents/docs/08-retrieval.md)) |
| **Retrieval** | embedder + your store ([15](../pydantic-ai/docs/15-rag.md)) | a node or tool | built-in retrieval action + Chroma ([8](../flink-agents/docs/08-retrieval.md)) |
| **Recovery after a crash** | none built in; Temporal / DBOS / Prefect via `durable_exec` | resume the thread from its last checkpoint; `durability=` decides what survives ([6](../langgraph/docs/06-checkpointers.md)) | automatic: the job restarts from its checkpoint and replays ([9](../flink-agents/docs/09-durable-execution.md)) |
| **Side effects exactly once** | the durable-execution engine's activities | finished `@task`s aren't rerun ([9](../langgraph/docs/09-durable-side-effects.md)) | `durable_execute` + action state store + reconciler ([9](../flink-agents/docs/09-durable-execution.md)) |
| **Human in the loop** | deferred tools: the run ends, you store and resume ([12](../pydantic-ai/docs/12-tool-permissions.md)) | `interrupt()` / `Command(resume=)`, across processes and days ([7](../langgraph/docs/07-human-in-the-loop.md)) | not inside a run (it would block the key): hand off through a topic |
| **Inspect or replay past steps** | the message history | `get_state_history`, forks ([8](../langgraph/docs/08-time-travel.md)) | savepoints and topic replay ([production 1](production/01-change-and-replay.md)), the trace log ([12](../flink-agents/docs/12-observability.md)) |
| **Parallel work** | `asyncio.gather` | `Send` fan-out ([11](../langgraph/docs/11-fan-out.md)) | stream parallelism by key; windows ([10](../flink-agents/docs/10-datastream-and-windows.md)) |
| **Multi-agent** | an agent in another's tool ([7](../pydantic-ai/docs/07-multi-agent.md)) | subgraphs, supervisor ([12](../langgraph/docs/12-subgraphs-and-supervisor.md)) | several actions or agents connected by events or topics |
| **Streaming to a user** | `run_stream`, partial structured output ([6](../pydantic-ai/docs/06-chat-and-streaming.md)) | `stream_mode` values/updates/messages/custom ([13](../langgraph/docs/13-streaming.md)) | none: an output per run |
| **Guardrails** | hooks before/after a run ([11](../pydantic-ai/docs/11-guardrails.md)) | nodes: a guard before the model ([5](../langgraph/docs/05-routing.md)) | rules in actions before and after the model ([production 2](production/02-untrusted-input.md)) |
| **MCP** | toolsets | `langchain-mcp-adapters` | `@mcp_server` resource ([11](../flink-agents/docs/11-mcp.md)) |
| **Testing without a model** | `TestModel`, `FunctionModel` ([8](../pydantic-ai/docs/08-testing.md)) | a fake chat model, stubs, `InMemorySaver` ([14](../langgraph/docs/14-testing.md)) | fake `RunnerContext`; a scripted `BaseChatModelSetup` in a real job ([13](../flink-agents/docs/13-testing.md)) |
| **Evals** | `pydantic_evals` ([16](../pydantic-ai/docs/16-evals.md)) | any eval library on the graph's output | `pydantic_evals` on the same prompt and tool ([production 6](production/06-evals.md)) |
| **Observability** | OpenTelemetry / Logfire ([production 5](production/05-observability-and-cost.md)) | stream modes, checkpoint history, LangSmith | Flink metrics, the trace log ([12](../flink-agents/docs/12-observability.md)) |
| **Runs on** | your process | your process (or the managed Agent Server) | a Flink cluster (MiniCluster locally, the Kubernetes operator in production) |

## What only one of them does

**PydanticAI**
- The tightest typed contract: output types, validators that send the error back to the model,
  and dependency injection, all checked by Pydantic.
- The best offline testing story: `TestModel` and `FunctionModel` replace the model anywhere.
- Small: one agent loop in your process, nothing to operate.

**LangGraph**
- Pauses that last days: `interrupt()` saves the run, and any process can resume it with the answer.
- Every intermediate state is kept: inspect, replay and fork past steps.
- Control flow you can draw, cap and test: cycles, fan-out, subgraphs.

**Flink Agents**
- Per-key state with no database: each key's memory lives with the worker that owns it,
  checkpointed together with the input position.
- A run per event of an unbounded stream, ordered per key, with backpressure, parallelism and
  recovery from the engine.
- The agent is one operator among Flink's: filter, window and join before any model call.

## What the runs showed

The lessons ran against the same small local model (`qwen3:1.7b`), so differences in quality
come from how each framework frames the call, not from the model:

| Finding | Where |
|---|---|
| Schema-valid output was often wrong, in all three: invented deploys, contradictory label and reason | [LangGraph 3](../langgraph/docs/03-llm-structured.md), [Flink 3](../flink-agents/docs/03-structured-output.md), [LangGraph capstone](../langgraph/docs/15-incident-response.md) |
| A tool argument with the wrong name: LangGraph's model got "unknown service" and invented an answer; Flink's got "execute failed" and invented one; PydanticAI sends the validation error back | [LangGraph 4](../langgraph/docs/04-tools.md), [Flink 4](../flink-agents/docs/04-tools.md) |
| `NativeOutput` (constrained JSON) on Ollama stops the model from calling tools at all | [PydanticAI 17](../pydantic-ai/docs/17-oncall.md) |
| Structured output costs Flink Agents two calls on Ollama; without a length limit, 10× slower | [Flink 3](../flink-agents/docs/03-structured-output.md) |
| The prompt injection in the sample log worked whenever only the model decided, and never when a rule ran first | [LangGraph 5](../langgraph/docs/05-routing.md), [11](../langgraph/docs/11-fan-out.md), [Flink 5](../flink-agents/docs/05-react-agent.md) |
| Durability had to be configured to work: LangGraph's default `async` lost the last checkpoints on `kill -9`; Flink's store only helps after a completed checkpoint | [LangGraph 6](../langgraph/docs/06-checkpointers.md), [Flink 9](../flink-agents/docs/09-durable-execution.md) |
| Rules in code, with the model choosing among few options, gave the most reliable results | [LangGraph 5](../langgraph/docs/05-routing.md), [the log-triage app](../flink-agents/README.md) |

**Which of these depend on the model.** Every run used `qwen3:1.7b`, a small local model; none was
repeated on a large hosted one. Read the findings in two groups:

- **Likely to shrink with a stronger model:** answering without calling the tools, stopping after
  one tool, writing a tool call as text, replies that aren't the requested JSON, summaries that
  change a fact's meaning, and how often an injected instruction is obeyed. Stronger models make
  these mistakes less often, though not never, and only an evaluation on your task says how often.
- **Independent of the model:** a schema checks the shape of an answer, not its truth; an
  instruction in the data is an attack surface for every model; durability works only as
  configured (LangGraph's default lost checkpoints on `kill -9`, whatever the model); constrained
  JSON on Ollama blocks tool calls by construction; a paused run waits until something resumes it;
  and checks in code (known ids, rules before the model) hold whatever the model says.

## Other frameworks

A short orientation, from each project's documentation in December 2026. The book's tracks don't
use these, but three of them, the clouds' own SDKs (Strands Agents, Google ADK and Microsoft Agent
Framework), are shown in code in [Writing agents with the clouds' own SDKs](cloud-sdks.md).

| Framework | What it is | Closest to | Durable state |
|---|---|---|---|
| [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/) | agents with handoffs, guardrails, sessions and tracing; sandboxed execution added in April 2026 | PydanticAI | sessions keep conversation history; long-running durability through the [Temporal integration](https://docs.temporal.io/develop/python/integrations/openai-agents-sdk) (GA March 2026) |
| [CrewAI](https://docs.crewai.com/en/guides/flows/mastering-flow-state) | role-based "crews" of agents, orchestrated by event-driven Flows | LangGraph (Flows) | `@persist` saves Flow state after each method; resume or fork from a saved state |
| [Microsoft Agent Framework](https://learn.microsoft.com/agent-framework/overview/agent-framework-overview) | successor to AutoGen and Semantic Kernel (Python, .NET): agents plus graph-based workflows | LangGraph | workflow [checkpoints](https://learn.microsoft.com/en-us/agent-framework/tutorials/workflows/checkpointing-and-resuming); pause for human approval and resume |
| [Strands Agents](https://strandsagents.com/) | AWS's SDK: a model-driven loop with tools, agents as tools, `Swarm` and `Graph` teams, and hooks; deployed to AgentCore Runtime | PydanticAI | session managers (files, S3, AgentCore Memory); a Runtime session lasts 8 hours at most |
| [Google ADK](https://adk.dev/agents/custom-agents/) | agents with sub-agents and workflow agents (`SequentialAgent`, `ParallelAgent`, `LoopAgent`) sharing session state | between PydanticAI and LangGraph | session state through a session service |
| [LlamaIndex Workflows](https://developers.llamaindex.ai/python/workflows/durable_workflows/) | event-driven steps: each step takes an event and returns the next | Flink Agents' event model, in one process | ephemeral by default; checkpoints you take, or a runtime plugin |
| [Temporal](https://docs.temporal.io/develop/python/integrations/openai-agents-sdk) (and DBOS, Restate) | durable-execution engines, not agent frameworks: workflows replay, activities run once | what PydanticAI's `durable_exec` plugs into | the engine's event history; crash recovery is automatic |

Two patterns stand out. Most frameworks now pair an agent loop with an explicit workflow
layer (CrewAI Flows, Microsoft's workflows, ADK's workflow agents, LangGraph). And durability is
increasingly delegated to engines built for it (Temporal, DBOS) rather than reimplemented.
Flink Agents is the only one here that starts from a stream processor: the right choice when
events, not requests, drive the agents.
