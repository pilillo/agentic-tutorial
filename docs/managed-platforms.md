# Managed agent platforms

The three frameworks in this book run where you run them: your process, your servers, your
Flink cluster. The large cloud and data platforms also offer to run agents for you, and they have
grown from "call a model" into full agent runtimes: sessions, memory, tool gateways, identity,
sandboxes, tracing and evaluation. This chapter is an orientation to them, on the axes the rest of
the book uses. The next one, [Writing agents with the clouds' own SDKs](cloud-sdks.md), shows the
code: one agent written and deployed with Strands on AWS, ADK on Google Cloud and Microsoft Agent
Framework on Azure.

**Checked in December 2026.** This is the fastest-moving part of the field: products are renamed,
merged or retired every few months (during 2026 alone, Google renamed its agent products and
OpenAI retired its Agent Builder). Treat every row as a pointer to the
vendor's current documentation, which the sources below link to, not as a specification.

## The platforms

**AWS: Amazon Bedrock AgentCore** is a set of services for agents written with any framework:
- **Runtime** runs your agent code. Each user session gets its own microVM, which is destroyed and
  sanitised when the session ends: after 15 minutes idle, or 8 hours at most. Session state is
  ephemeral; durable context belongs in Memory.
- **Memory** keeps short- and long-term memory.
- **Gateway** turns APIs and functions into tools that agents call over MCP.
- **Identity** manages the credentials agents use to call other services on a user's behalf.
- **Code Interpreter and Browser** are sandboxed tools.
- **Observability** traces runs.
- **Policy and Evaluations** were added in preview in December 2025.

AWS's documentation names LangGraph, CrewAI and Strands Agents as supported frameworks;
Strands is AWS's own SDK ([in code](cloud-sdks.md)).
([Runtime sessions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-sessions.html),
[release notes](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/release-notes.html),
[FAQ](https://aws.amazon.com/bedrock/agentcore/faqs/).) The older **Bedrock Agents** service is
the configuration-based alternative: you describe the agent and its actions, and AWS runs the loop.

**Google: Vertex AI Agent Builder**, which Google's release notes now call the Agent Platform; its
runtime, Vertex AI Agent Engine, is called Agent Runtime there. It deploys agents built with
Google's open-source Agent Development Kit (ADK, [in code](cloud-sdks.md)) and other frameworks, including LangGraph. Around
the runtime are Sessions, Memory Bank (long-term memories generated from conversations) and Code
Execution (a managed sandbox). Google's own documentation names memory poisoning as a risk of
Memory Bank.
([Agent Builder](https://docs.cloud.google.com/agent-builder),
[release notes](https://docs.cloud.google.com/agent-builder/release-notes),
[Memory Bank](https://cloud.google.com/vertex-ai/generative-ai/docs/agent-engine/memory-bank/overview).)

**Microsoft: Foundry Agent Service**, with **Microsoft Agent Framework** ([in code](cloud-sdks.md); 1.0, the successor to
Semantic Kernel and AutoGen):
- **Prompt agents** are declarative: Microsoft runs the loop. They reached general availability in
  March 2026.
- **Hosted agents** run your code (Agent Framework, LangGraph or others) as containers, with an
  isolated sandbox per session. They were in preview in March 2026, and Microsoft later announced
  general availability.
- **Managed memory** across sessions was in preview.
- **Tools** connect over MCP, A2A and OpenAPI.
- **Evaluations** include continuous monitoring.

([Agent Service overview](https://learn.microsoft.com/azure/foundry/agents/overview),
[hosted agents](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents),
[March 2026 announcement](https://devblogs.microsoft.com/foundry/foundry-agent-service-ga/).)

**Databricks: Agent Bricks**, built on the earlier Mosaic AI Agent Framework:
- **Agents** are written in Python with a framework of your choice and served as endpoints.
- **MLflow 3** records traces, and evaluates with LLM judges and expert feedback.
- **Unity Catalog** governs tools next to data: its functions serve as tools, and since 2026 it
  also governs MCP connections to external sources.
- **Added at the 2026 Data + AI Summit:** managed agent memory, and a sandbox for running code
  with downscoped data access.

([Develop agents on Databricks](https://docs.databricks.com/aws/en/agents/custom-agents/build-agents),
[Agent Bricks](https://docs.databricks.com/generative-ai/agent-bricks),
[DAIS 2026 announcement](https://www.databricks.com/blog/agent-bricks-dais-2026).)

**The model vendors** host agents too:
- **Anthropic's Claude Managed Agents** (beta) runs a prebuilt agent harness for you. Sessions
  keep the conversation, the sandbox's files and the outputs on the server, and the sandbox is
  Anthropic's or one you host
  ([overview](https://platform.claude.com/docs/en/managed-agents/overview)).
- **OpenAI's Responses API** runs hosted tools (web search, file search, code interpreter) next to
  the model, and its Agents SDK is the code-first way to build on it. Its visual Agent Builder and
  its Evals product were retired on November 30, 2026; OpenAI points to the Agents SDK for code,
  and to Workspace Agents in ChatGPT for agents defined in plain language
  ([AgentKit page, with the June 2026 update](https://openai.com/index/introducing-agentkit/)).

## Compared on this book's axes

| | AWS AgentCore | Google Agent Platform | Microsoft Foundry | Databricks Agent Bricks | Claude Managed Agents |
|---|---|---|---|---|---|
| **Who runs the loop** | your framework, in their runtime | ADK or another framework, in their runtime | Microsoft (prompt agents), or your framework in a container (hosted agents) | your code on their serving, or Agent Bricks' builders | Anthropic's harness |
| **Session memory** | per session, ephemeral; Memory for context that lasts | Sessions | managed by the service | yours, or managed memory | on the server, per session |
| **Long-term memory** | AgentCore Memory | Memory Bank | managed memory (preview) | managed memory (2026) | memory stores (beta) |
| **Tools and identity** | Gateway (MCP), Identity | ADK tools, tool governance | MCP, A2A, OpenAPI | Unity Catalog functions and MCP, governed | built-in tools (shell, files) in the sandbox |
| **Sandboxed code** | Code Interpreter; microVM per session | Code Execution | sandbox per session (hosted agents) | Databricks Sandbox | cloud or self-hosted sandbox |
| **Observability and evals** | Observability; Evaluations | Cloud tracing; evaluation service | tracing; evaluations with monitoring | MLflow tracing and evaluation | events and session history |
| **Frameworks it hosts** | any (LangGraph, CrewAI, Strands named) | ADK, LangGraph and others | Agent Framework, LangGraph and others | any Python framework | none: it is the agent |
| **Lock-in** | low for the code, high for the surrounding services | medium: ADK is open source, the services aren't | medium | high: data, tools and evals live in the lakehouse | high: the harness is theirs |

Human approval and durability are the columns this table leaves out on purpose. Every platform
offers some way to pause for a person or confirm a tool call, but the mechanisms differ and change
quickly. And none of them makes your side effects safe to repeat. Check both on the platform's
current documentation, against the questions in
[controlling what an agent may do](agent-control.md) and
[stateless and stateful agents](architecture.md).

**A gap: stream agents.** Every platform above is shaped around sessions and requests: a user, a
conversation, a job. None of them runs an agent for every event of a keyed stream, with state per
key, which is what [Flink Agents](../flink-agents/docs/index.md) does. For that, the managed
options are Flink Agents on a managed Flink service, or a streaming vendor's own offering:
Confluent's [Streaming Agents](https://docs.confluent.io/cloud/current/ai/streaming-agents/overview.html)
define agents and tools in Flink SQL (`CREATE TOOL`, `CREATE AGENT`) and run them over streams
in Confluent Cloud, with function-based and MCP tools.

## What a platform takes off your plate, and what stays yours

A platform runs, for you:

- **deployment and scaling** of the agent's code
- **sessions and memory**, without a database to run
- **identity and credentials** for tools that act on a user's behalf
- **sandboxes** for code the model writes ([production 8](production/08-sandboxes.md) compares
  them)
- **tracing**, and often evaluation tooling

What stays yours, on any platform:

- **side effects that are safe to repeat.** A retried tool call still needs an idempotency key
  ([LangGraph 9](../langgraph/docs/09-durable-side-effects.md),
  [Flink 9](../flink-agents/docs/09-durable-execution.md)).
- **untrusted input.** Prompt injection is a design problem, not an infrastructure one
  ([untrusted input](production/02-untrusted-input.md)).
- **evaluation.** A platform can run your evals; it can't decide what "right" means for your task
  ([Evaluating agents](evaluation/02-error-analysis.md)).
- **whether you need an agent at all** ([do you need an agent?](agent-or-not.md)).

The frameworks in this book and these platforms aren't alternatives: most platforms host agents
written with LangGraph and similar frameworks, and some host PydanticAI agents the same way, as code
in a container. The choice is where the agent runs and who operates what around it, not how the
agent is written.
