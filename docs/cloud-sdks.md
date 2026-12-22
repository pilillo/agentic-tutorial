# Writing agents with the clouds' own SDKs

The frameworks in this book run anywhere. Each of the three large clouds also publishes its own
agent SDK, shaped around its own runtime:

- **AWS: Strands Agents**, deployed to **Amazon Bedrock AgentCore Runtime**
- **Google: the Agent Development Kit (ADK)**, deployed to **Vertex AI Agent Engine**
- **Microsoft: Microsoft Agent Framework**, deployed to **Foundry Agent Service** as a hosted agent

All three are open source and could run outside their cloud: Strands and Agent Framework can call
other providers' models, and ADK can call non-Gemini models. But each is easiest
on its own cloud, where its sessions, memory, identity and tracing connect with little code.
[Managed agent platforms](managed-platforms.md) describes those runtimes. This chapter shows the
code: one small agent, written in each SDK, concept by concept, then deployed.

**Checked in December 2026**, against these versions. The code below was checked by building
every agent with the installed packages; no model was called and nothing was deployed.

| | AWS | Google | Microsoft |
|---|---|---|---|
| **SDK** | `strands-agents` 1.70 | `google-adk` 2.17 | `agent-framework-core` 1.29, `agent-framework-foundry` 2.1 |
| **Runtime SDK** | `bedrock-agentcore` 1.30 | `google-cloud-aiplatform[agent_engines]` 2.13 | `agent-framework-foundry-hosting-responses` 1.0.0rc2 (preview) |
| **Deploy tool** | AgentCore CLI 1.7 (npm `@aws/agentcore`) | `adk deploy agent_engine`, or the Vertex AI SDK | Azure Developer CLI (`azd`) 1.37+ with the `microsoft.foundry` extension |

These SDKs change fast. In 2026 alone, ADK reached 2.0, Agent Framework replaced Semantic Kernel and
AutoGen, and the AgentCore starter toolkit gave way to a new CLI. Treat the names below as a guide
to the current docs, which the sources at the end of each section link to.

## When to use a cloud's own SDK

Choose one when the agent will live on that cloud and you want its services without glue code:
the session store, long-term memory, identity for tools that act on a user's behalf, and tracing.
Choose a framework from this book when the agent must run in more than one place, or when you
need what the cloud SDKs do less of. For example, [LangGraph](../langgraph/docs/index.md) has
durable checkpoints and time travel, and [Flink Agents](../flink-agents/docs/index.md) runs an
agent per event of a stream.

The two choices aren't exclusive. All three runtimes also host agents written with other frameworks,
as [managed agent platforms](managed-platforms.md) explains. Whichever you pick, first ask
[whether you need an agent at all](agent-or-not.md).

## The example

An order-support agent, the same in each SDK:

- a tool, `get_order_status`, that looks up an order
- a structured reply, `OrderReply`
- a conversation that remembers earlier turns
- a refunds agent it hands work to, whose `issue_refund` tool runs only after a person approves

The order data is a dictionary so that the code stays short. In a real agent it would be a call to
your order service.

## An agent and a tool

The three SDKs agree on the basics. A tool is a plain Python function whose docstring and type
hints become the schema the model sees. An agent is a model, an instruction, and a list of tools.
The loop that calls the model, runs the tools and calls the model again is the one from
[the agent loop](agent-harness.md), and it is inside the SDK. Compare
[PydanticAI's tools](../pydantic-ai/docs/03-tools.md).

**Strands** (`orders_agent.py`). The model defaults to Claude on Amazon Bedrock; pass `model=` for
another one.

<!-- sdk: aws -->
```python
from pydantic import BaseModel
from strands import Agent, tool
from strands.hooks import BeforeToolCallEvent

ORDERS = {"A-1001": "shipped", "A-1002": "delivered"}
SYSTEM_PROMPT = "You answer questions about orders. Use the tools; never guess a status."


@tool
def get_order_status(order_id: str) -> str:
    """Look up the shipping status of an order.

    Args:
        order_id: The order number, such as "A-1001".
    """
    return ORDERS.get(order_id, "unknown order")


agent = Agent(system_prompt=SYSTEM_PROMPT, tools=[get_order_status])
```

<!-- sdk: aws compile -->
```python
result = agent("Where is order A-1001?")
print(result)  # the text of the final answer
```

**ADK** (`orders/agent.py`). ADK expects a package with an `agent.py` that defines `root_agent`, so
that `adk run`, `adk web` and `adk deploy` can find it. Tools may be plain functions.

<!-- sdk: gcp -->
```python
from google.adk.agents import Agent
from google.adk.tools import FunctionTool
from pydantic import BaseModel

MODEL = "gemini-2.5-flash"  # any Gemini model your project can use
ORDERS = {"A-1001": "shipped", "A-1002": "delivered"}
INSTRUCTION = "You answer questions about orders. Use the tools; never guess a status."


def get_order_status(order_id: str) -> str:
    """Look up the shipping status of an order.

    Args:
        order_id: The order number, such as "A-1001".
    """
    return ORDERS.get(order_id, "unknown order")


root_agent = Agent(name="orders", model=MODEL, instruction=INSTRUCTION, tools=[get_order_status])
```

The package's `orders/__init__.py` holds one line, `from . import agent`. An ADK agent doesn't run
by itself: a `Runner` runs it against a session store and yields events. The final response is one
of those events.

<!-- sdk: gcp compile -->
```python
import asyncio

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types


async def ask(text: str) -> None:
    sessions = InMemorySessionService()
    runner = Runner(app_name="orders", agent=root_agent, session_service=sessions)
    session = await sessions.create_session(app_name="orders", user_id="customer-7")
    message = types.Content(role="user", parts=[types.Part(text=text)])
    async for event in runner.run_async(
        user_id="customer-7", session_id=session.id, new_message=message
    ):
        if event.is_final_response():
            print(event.content.parts[0].text)


asyncio.run(ask("Where is order A-1001?"))
```

**Agent Framework** (`orders_agent.py`). The agent is built on a chat client: here
`FoundryChatClient`, which calls a model deployed in a Foundry project. Parameter descriptions go
in `Annotated`.

<!-- sdk: az -->
```python
import os
from typing import Annotated

from agent_framework import Agent, Message, tool
from agent_framework.foundry import FoundryChatClient
from azure.identity import DefaultAzureCredential
from pydantic import BaseModel

ORDERS = {"A-1001": "shipped", "A-1002": "delivered"}
INSTRUCTIONS = "You answer questions about orders. Use the tools; never guess a status."


@tool
def get_order_status(order_id: Annotated[str, "The order number, such as A-1001."]) -> str:
    """Look up the shipping status of an order."""
    return ORDERS.get(order_id, "unknown order")


client = FoundryChatClient(
    project_endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"],
    model=os.environ["FOUNDRY_MODEL"],  # a model deployment in the project
    credential=DefaultAzureCredential(),
)
agent = Agent(client=client, name="orders", instructions=INSTRUCTIONS, tools=[get_order_status])
```

<!-- sdk: az compile -->
```python
import asyncio

result = asyncio.run(agent.run("Where is order A-1001?"))
print(result.text)
```

Strands is synchronous by default, with `invoke_async` and `stream_async` for async code. ADK and
Agent Framework are async.

## Structured output

All three validate the final answer against a Pydantic model, like
[PydanticAI's structured output](../pydantic-ai/docs/02-structured-output.md).

<!-- sdk: aws -->
```python
class OrderReply(BaseModel):
    order_id: str
    status: str
    next_step: str
```

**Strands** takes the model per call (or as `structured_output_model=` on the agent):

<!-- sdk: aws compile -->
```python
result = agent("Where is order A-1002?", structured_output_model=OrderReply)
reply: OrderReply = result.structured_output
```

**ADK** sets it on the agent, with `output_schema`. `output_key` also saves the answer in the
session's state, where later agents and tools can read it.

<!-- sdk: gcp -->
```python
class OrderReply(BaseModel):
    order_id: str
    status: str
    next_step: str


reply_agent = Agent(
    name="order_reply",
    model=MODEL,
    instruction="Report the status of the order the user names.",
    output_schema=OrderReply,
    output_key="last_reply",
)
```

An ADK agent with `output_schema` answers in that shape, so it suits a step in a pipeline more
than a chat agent with tools.

**Agent Framework** passes it as the `response_format` option, per call or in the agent's
`default_options`. The parsed object is in `result.value`.

<!-- sdk: az -->
```python
class OrderReply(BaseModel):
    order_id: str
    status: str
    next_step: str
```

<!-- sdk: az compile -->
```python
result = asyncio.run(agent.run("Where is order A-1002?", options={"response_format": OrderReply}))
reply: OrderReply = result.value
```

## Conversation and memory

[Short-term memory](../pydantic-ai/docs/13-short-term-memory.md) is the conversation so far;
[long-term memory](../pydantic-ai/docs/14-long-term-memory.md) is what the agent keeps about a user
across conversations. Each SDK keeps the first locally and hands both to its cloud when deployed.

| | Conversation, locally | Conversation, deployed | Long-term memory |
|---|---|---|---|
| **Strands** | the `Agent` object keeps its messages | a session manager: AgentCore Memory, S3 or files | AgentCore Memory strategies (summaries, preferences, facts) |
| **ADK** | `InMemorySessionService` | `VertexAiSessionService` (Agent Engine Sessions) or `DatabaseSessionService` | `VertexAiMemoryBankService` (Memory Bank) |
| **Agent Framework** | an `AgentSession` passed to `run` | the hosting server's session store | `FoundryMemoryProvider` (preview) |

**Strands with AgentCore Memory.** The session manager saves every message to AgentCore Memory
under a session and an actor, and it loads earlier messages when the agent is created. So you create
one agent per session, not one for the whole process.

<!-- sdk: aws compile -->
```python
from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig
from bedrock_agentcore.memory.integrations.strands.session_manager import (
    AgentCoreMemorySessionManager,
)


def agent_for(session_id: str, user_id: str) -> Agent:
    memory = AgentCoreMemorySessionManager(
        AgentCoreMemoryConfig(memory_id="orders-memory-id", session_id=session_id, actor_id=user_id),
        region_name="us-east-1",
    )
    return Agent(system_prompt=SYSTEM_PROMPT, tools=[get_order_status], session_manager=memory)
```

**ADK with Agent Engine.** The runner takes a session service and a memory service. Both are
backed by an Agent Engine instance. Add the `load_memory` or `preload_memory` tool to let the agent
read Memory Bank, and call `memory_service.add_session_to_memory(session)` to write a finished
conversation to it. Once deployed on Agent Engine, these services are set up for you.

<!-- sdk: gcp compile -->
```python
from google.adk.memory import VertexAiMemoryBankService
from google.adk.sessions import VertexAiSessionService

PROJECT, LOCATION, ENGINE_ID = "my-project", "us-central1", "1234567890"

runner = Runner(
    app_name="orders",
    agent=root_agent,
    session_service=VertexAiSessionService(PROJECT, LOCATION, ENGINE_ID),
    memory_service=VertexAiMemoryBankService(PROJECT, LOCATION, ENGINE_ID),
)
```

**Agent Framework with a session and Foundry memory.** A session holds the conversation, and you
pass it to every run. Long-term memory is a *context provider*, which adds relevant memories to
each run and writes new ones after it.

<!-- sdk: az compile -->
```python
from agent_framework.foundry import FoundryMemoryProvider


async def chat() -> None:
    session = agent.create_session()
    await agent.run("Where is order A-1001?", session=session)
    await agent.run("And when will it arrive?", session=session)  # "it" is A-1001


memory = FoundryMemoryProvider(
    project_endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"],
    credential=DefaultAzureCredential(),
    memory_store_name="orders-memory",
    scope="customer-7",  # whose memories these are
)
remembering = Agent(client=client, instructions=INSTRUCTIONS, tools=[get_order_status],
                    context_providers=[memory])
```

The user id that scopes memory must come from the authenticated caller, never from the prompt. If a
user can name another user's id, they can read that user's memories. Google's documentation names
memory poisoning as a risk of Memory Bank ([untrusted input](production/02-untrusted-input.md)).

## Handing off to another agent

[Multi-agent systems](multi-agent.md) describes two basic patterns. In *agent as a tool*, the
orchestrator calls a specialist and gets its answer back. In a *handoff*, the specialist takes over
the conversation. Strands and Agent Framework make the first one a single line. ADK's default is
the second. Compare [PydanticAI's delegation](../pydantic-ai/docs/07-multi-agent.md) and
[LangGraph's supervisor](../langgraph/docs/12-subgraphs-and-supervisor.md).

**Strands**: an `Agent` in another agent's `tools` becomes a tool, named after the agent and
described by its `description`. For handoffs, `strands.multiagent` has `Swarm` (agents hand off
to each other) and `GraphBuilder` (a fixed graph).

<!-- sdk: aws -->
```python
@tool
def issue_refund(order_id: str, reason: str) -> str:
    """Refund an order in full.

    Args:
        order_id: The order to refund.
        reason: Why the customer wants the refund.
    """
    return f"refund issued for {order_id}"


refunds = Agent(
    name="refunds",
    description="Handles refund requests for an order.",
    system_prompt="You handle refunds. Refund only delivered orders.",
    tools=[get_order_status, issue_refund],
)
orchestrator = Agent(system_prompt=SYSTEM_PROMPT, tools=[get_order_status, refunds])
```

**ADK**: agents listed in `sub_agents` can take over the conversation. The model calls the
built-in `transfer_to_agent` tool, and the sub-agent answers the user from then on. For agent as a
tool, wrap it: `AgentTool(agent=refunds)`. ADK also has workflow agents (`SequentialAgent`,
`ParallelAgent`, `LoopAgent`) for fixed orders of steps.

<!-- sdk: gcp -->
```python
def issue_refund(order_id: str, reason: str) -> str:
    """Refund an order in full.

    Args:
        order_id: The order to refund.
        reason: Why the customer wants the refund.
    """
    return f"refund issued for {order_id}"


refunds = Agent(
    name="refunds",
    model=MODEL,
    description="Handles refund requests for an order.",
    instruction="You handle refunds. Refund only delivered orders.",
    tools=[get_order_status, FunctionTool(issue_refund, require_confirmation=True)],
)
root_agent = Agent(
    name="orders",
    model=MODEL,
    instruction=INSTRUCTION,
    tools=[get_order_status],
    sub_agents=[refunds],
)
```

**Agent Framework**: `as_tool()` turns an agent into a tool. For handoffs, group chat and
planner-led ("Magentic") teams, the `agent-framework-orchestrations` package has `HandoffBuilder`,
`GroupChatBuilder` and `MagenticBuilder`. `WorkflowBuilder` builds explicit graphs with checkpoints.

<!-- sdk: az -->
```python
@tool(approval_mode="always_require")
def issue_refund(
    order_id: Annotated[str, "The order to refund."],
    reason: Annotated[str, "Why the customer wants the refund."],
) -> str:
    """Refund an order in full."""
    return f"refund issued for {order_id}"


refunds = Agent(
    client=client,
    name="refunds",
    description="Handles refund requests for an order.",
    instructions="You handle refunds. Refund only delivered orders.",
    tools=[get_order_status, issue_refund],
)
orchestrator = Agent(client=client, name="orders", instructions=INSTRUCTIONS,
                     tools=[get_order_status, refunds.as_tool()])
```

## Asking a person before a tool runs

A refund must wait for a person
([tool permissions and human approval](../pydantic-ai/docs/12-tool-permissions.md),
[LangGraph's interrupts](../langgraph/docs/07-human-in-the-loop.md)). All three SDKs pause the run,
return the pending call to your code, and resume when you send the answer back. They differ in
where you declare it.

**Strands** pauses from a *hook*. A hook is a function called at points in the loop. This one runs
before every tool call. `event.interrupt` stops the run the first time. When the run is resumed, it
returns the person's answer. Setting `cancel_tool` skips the tool and tells the model why.

<!-- sdk: aws -->
```python
def approve_refunds(event: BeforeToolCallEvent) -> None:
    if event.tool_use["name"] != "issue_refund":
        return
    answer = event.interrupt("approve_refund", reason=event.tool_use["input"])
    if answer != "yes":
        event.cancel_tool = "A person declined this refund."


refunds = Agent(
    name="refunds",
    description="Handles refund requests for an order.",
    system_prompt="You handle refunds. Refund only delivered orders.",
    tools=[get_order_status, issue_refund],
    hooks=[approve_refunds],
)
```

<!-- sdk: aws compile -->
```python
result = refunds("Please refund A-1002, it arrived broken.")
while result.stop_reason == "interrupt":
    answers = []
    for interrupt in result.interrupts:
        print("Approve?", interrupt.reason)
        answers.append({"interruptResponse": {"interruptId": interrupt.id, "response": input()}})
    result = refunds(answers)
```

**ADK** declares it on the tool: `FunctionTool(issue_refund, require_confirmation=True)`, as in
the refunds agent above. `require_confirmation` also accepts a function of the tool's arguments,
for example to confirm only refunds above an amount. The run then emits a function call named
`adk_request_confirmation` instead of running the tool. Your client answers it with a function
response carrying `{"confirmed": true}` (or `false`) in the same session. A tool can also ask
mid-way, by calling `tool_context.request_confirmation()`.

**Agent Framework** declares it on the tool too: `@tool(approval_mode="always_require")`, as
above. The run returns with `user_input_requests`, and each one becomes an approval response that
you send back in the same session.

<!-- sdk: az compile -->
```python
async def refund_with_approval() -> None:
    session = refunds.create_session()
    result = await refunds.run("Please refund A-1002, it arrived broken.", session=session)
    while result.user_input_requests:
        answers = []
        for request in result.user_input_requests:
            print("Approve?", request.function_call.name, request.function_call.arguments)
            answers.append(request.to_function_approval_response(approved=input() == "yes"))
        result = await refunds.run(Message("user", answers), session=session)
```

All three keep the paused run in the agent or its session. A local paused run is lost if the process
dies before the person answers. Deployed, the runtime keeps the session for you, but only for as long as it
keeps sessions (see below). If an approval can take days, save the pending request in your own
store, as [the escalation example](../foundations/escalation.py) does.

Other places to put checks: Strands hooks before and after model and tool calls; ADK's
`before_model_callback`, `before_tool_callback` and the matching `after_` callbacks, and plugins;
Agent Framework's agent, chat and function *middleware*. These are where
[guardrails](../pydantic-ai/docs/11-guardrails.md) go.

## Running and testing locally

- **Strands**: it is plain Python, so you run the script. The AgentCore CLI's `agentcore dev` serves the
  agent locally on the same HTTP contract as the Runtime, with traces.
- **ADK**: `adk run orders` chats in the terminal. `adk web` opens a browser UI that shows every event,
  tool call and state change. `adk api_server` serves the agent over HTTP. `adk eval` runs eval sets
  against it.
- **Agent Framework**: you run the script as well. `python main.py` (below) serves the hosted-agent
  protocol on port 8088, and `azd ai agent run` does the same through the Foundry tooling. The
  framework's `devui` package is a local browser UI.

For tests without a model, each SDK lets you pass your own model object: a Strands `Model`, an ADK
`BaseLlm`, or an Agent Framework chat client. Write one that returns scripted replies, as the book's
[testing lesson](../pydantic-ai/docs/08-testing.md) does with PydanticAI's `TestModel`.

## Deploying

Each runtime expects a small entrypoint that turns an HTTP request into an agent run. Each deploy
tool then packages the code, provisions the runtime and gives you an endpoint.

### AWS: AgentCore Runtime

AgentCore Runtime calls `POST /invocations` and `GET /ping` on port 8080. `BedrockAgentCoreApp`
serves both, and its entrypoint receives the JSON payload and a context holding the Runtime session id.
Each session gets its own microVM, which ends after 15 minutes idle or 8 hours at most.

<!-- sdk: aws -->
```python
from bedrock_agentcore import BedrockAgentCoreApp
from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig
from bedrock_agentcore.memory.integrations.strands.session_manager import (
    AgentCoreMemorySessionManager,
)

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload, context):
    memory = AgentCoreMemorySessionManager(
        AgentCoreMemoryConfig(
            memory_id="orders-memory-id",
            session_id=context.session_id,
            actor_id="customer-7",  # in production: the authenticated caller, never the payload
        ),
        region_name="us-east-1",
    )
    agent = Agent(system_prompt=SYSTEM_PROMPT, tools=[get_order_status, refunds],
                  session_manager=memory)
    return {"result": str(agent(payload["prompt"]))}


if __name__ == "__main__":
    app.run()
```

The AgentCore CLI (Node.js 20.12+, and `uv` for Python agents) creates the project, including a
Memory resource and the CDK app that provisions it. The entrypoint goes in `app/agent/main.py`, and
the template packages it as a zip (`agent-python-strands-container` builds a container instead):

```bash
npm install -g @aws/agentcore
agentcore create --name Orders --template agent-python-strands
cd Orders
agentcore dev                       # run locally
agentcore deploy                    # package and deploy
agentcore invoke --runtime agent --payload '{"prompt": "Where is order A-1001?"}'
agentcore logs runtime --since 30m
agentcore traces runtime list --since 30m
```

`agentcore invoke --help` lists the flags your version accepts. The quickstart and the command
reference show different ones. The older Python `bedrock-agentcore-starter-toolkit` also installs
a command named `agentcore`, but it is deprecated. Uninstall it if it shadows the new CLI. From your
own code, boto3's `bedrock-agentcore` client calls `invoke_agent_runtime` with the runtime's ARN
and a `runtimeSessionId`.

**Without code:** the CLI's *harness* runs an agent defined in configuration (model, prompt,
tools, memory), and the older **Bedrock Agents** service does the same from the console or API.
AWS then runs the loop.

([AgentCore CLI](https://github.com/aws/agentcore-cli),
[CLI quickstart](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.html),
[Runtime sessions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-sessions.html),
[Strands Agents](https://strandsagents.com/).)

### Google: Vertex AI Agent Engine

Agent Engine (called "Agent Runtime" in Google's newer docs) runs an ADK agent wrapped in
`AdkApp`, which provides sessions, memory and streaming queries. The simplest deploy is the ADK
CLI, pointed at the agent's package:

```bash
pip install "google-cloud-aiplatform[agent_engines,adk]"
gcloud auth application-default login
adk deploy agent_engine --project=my-project --region=us-central1 --display_name=orders orders
```

You can do the same from Python, which also lets you set the runtime's requirements,
environment variables, service account and scaling:

<!-- sdk: gcp compile -->
```python
import vertexai
from vertexai.agent_engines import AdkApp

client = vertexai.Client(project="my-project", location="us-central1")
remote = client.agent_engines.create(
    agent=AdkApp(agent=root_agent),
    config={
        "display_name": "orders",
        "requirements": ["google-cloud-aiplatform[agent_engines,adk]"],
        "extra_packages": ["./orders"],
        "staging_bucket": "gs://my-staging-bucket",
    },
)
```

To call the deployed agent, use its resource name. On Agent Engine, the agent's sessions and
Memory Bank are the engine's own:

<!-- sdk: gcp compile -->
```python
remote = client.agent_engines.get(
    name="projects/my-project/locations/us-central1/reasoningEngines/1234567890"
)


async def ask_remote() -> None:
    async for event in remote.async_stream_query(user_id="customer-7", message="Where is A-1001?"):
        print(event)
```

ADK agents can also go to Cloud Run (`adk deploy cloud_run`) or GKE (`adk deploy gke`), where you
run the session store yourself.

**Without code:** the Agent Builder console in Google Cloud creates agents from configuration.

([ADK](https://google.github.io/adk-docs/),
[Agent Builder](https://docs.cloud.google.com/agent-builder),
[Memory Bank](https://cloud.google.com/vertex-ai/generative-ai/docs/agent-engine/memory-bank/overview).)

### Microsoft: Foundry hosted agents

A hosted agent is a container that Foundry runs in a VM-isolated sandbox per session. `$HOME` and
`/files` persist across turns, and a session ends after an idle timeout (15 minutes by default, up to
4 hours). The container serves the Foundry *Responses* protocol, and `ResponsesHostServer` serves it
for an Agent Framework agent (`main.py`):

<!-- sdk: az -->
```python
from agent_framework.foundry import ResponsesHostServer

if __name__ == "__main__":
    ResponsesHostServer(orchestrator).run()  # port 8088
```

The hosting packages are prereleases: install them with `pip install --pre
agent-framework-foundry-hosting-responses`. The Azure Developer CLI builds the image, pushes it,
and creates the agent version:

```bash
azd ext install microsoft.foundry
azd auth login
azd ai agent init --protocol responses --deploy-mode code   # writes azure.yaml
azd env set AZURE_AI_MODEL_DEPLOYMENT_NAME my-model-deployment
azd ai agent run                     # local, on http://localhost:8088
azd ai agent invoke --local "Where is order A-1001?"
azd up                               # provision and deploy
azd ai agent invoke "Where is order A-1001?"
```

After the first `azd up`, `azd deploy` ships code changes alone.

Foundry injects `FOUNDRY_PROJECT_ENDPOINT` and the Application Insights connection string, so
traces arrive without extra setup. The image must be `linux/amd64`. Keep secrets out of the image
and its environment variables: the agent's managed identity is how it reaches other services.
From Python, the deployed agent answers like any OpenAI Responses endpoint:

<!-- sdk: az compile -->
```python
from azure.ai.projects import AIProjectClient

project = AIProjectClient(
    endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"], credential=DefaultAzureCredential()
)
openai_client = project.get_openai_client(agent_name="orders")
response = openai_client.responses.create(input="Where is order A-1001?")
print(response.output_text)
```

**Without code:** a *prompt agent* is defined by its model, instructions and tools. Microsoft runs
the loop, and the agent has been generally available since March 2026:

<!-- sdk: az compile -->
```python
from azure.ai.projects.models import PromptAgentDefinition

project.agents.create_version(
    agent_name="orders-faq",
    definition=PromptAgentDefinition(
        model="my-model-deployment",
        instructions="You answer questions about our shipping policy.",
    ),
)
```

([Hosted agents](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents),
[deploy your own code](https://learn.microsoft.com/azure/foundry/agents/quickstarts/quickstart-deploy-own-code),
[Agent Framework hosting samples](https://github.com/microsoft/agent-framework/tree/main/python/samples/04-hosting/foundry-hosted-agents),
[Agent Framework](https://learn.microsoft.com/agent-framework/overview/agent-framework-overview).)

## Side by side

| | Strands + AgentCore | ADK + Agent Engine | Agent Framework + Foundry | PydanticAI | LangGraph |
|---|---|---|---|---|---|
| **A tool** | `@tool` function | plain function, `FunctionTool` | `@tool` function | `@agent.tool` | `@tool`, `ToolNode` |
| **Structured output** | `structured_output_model` | `output_schema` | `response_format` | `output_type` | `with_structured_output` |
| **Conversation** | in the `Agent`; session managers | session services | `AgentSession` | message history you pass | checkpointer, per thread |
| **Long-term memory** | AgentCore Memory | Memory Bank | Foundry memory (preview) | yours | store |
| **Agent as a tool / handoff** | agent in `tools` / `Swarm` | `AgentTool` / `sub_agents` | `as_tool()` / `HandoffBuilder` | tool calling an agent | supervisor, subgraphs |
| **Human approval** | hook + `interrupt` | `require_confirmation` | `approval_mode` | deferred tools | `interrupt` + checkpoint |
| **Durable runs** | per session, ephemeral | per session | workflow checkpoints | yours (or a durable-execution integration) | checkpoints, time travel |
| **Runs best on** | AWS | Google Cloud | Azure | anywhere | anywhere |
| **Lock-in** | low for the code, high for the services | medium | medium | low | low |

The rows that look alike really are alike. A team that knows one of these can read the others in
an afternoon. The rows that differ are durability and where the state lives, and those are what
the [production chapters](production-concerns.md) are about.

## What stays yours

Moving to a cloud SDK leaves you with the same open problems as the rest of the book:

- **Side effects that are safe to repeat.** A runtime that retries a session will repeat
  `issue_refund` unless the tool takes an idempotency key
  ([LangGraph 9](../langgraph/docs/09-durable-side-effects.md)).
- **Untrusted input.** Order notes, emails and web pages can carry instructions
  ([untrusted input](production/02-untrusted-input.md)).
- **Evaluation.** `adk eval`, AgentCore Evaluations and Foundry evaluations run your checks. Deciding
  what to check is the work in [error analysis](evaluation/02-error-analysis.md) and
  [evals](production/06-evals.md).
- **Limits on sessions.** A session that ends after 15 minutes idle or 8 hours (AgentCore), or after its
  idle timeout (Foundry), takes its in-memory state with it. Anything the next session needs
  belongs in memory or in your own store.
