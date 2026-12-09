# The agent loop: how an agent works

An "agent" is a language model called in a loop by ordinary code. The model only turns text into
more text. It can't check a service, read a database or remember anything between calls. The
code around it, the **harness**, does all of that. Every framework in this book is this loop,
plus what the loop leaves out.

This chapter takes one small agent apart. First the ideas: what one step is, what happens when
the model "calls a tool", and what the result does to the loop. Then the code, about 100 lines
of plain Python with no framework: [`foundations/harness.py`](../foundations/harness.py).

## The example: a failing checkout

An on-call engineer asks: *"Checkout has been failing since about 14:00. What should we do?"*

The agent has two tools. Each is a plain function that returns a line of text:

| Tool | Returns for `checkout` |
|---|---|
| `error_rate(service)` | `12.0% of requests failing in the last 15 minutes` |
| `recent_deploys(service)` | `v2.4.1 at 14:02: payment client timeout lowered from 30s to 3s` |

It must answer with a JSON object: a cause, and one of three actions, `rollback`, `scale_up`
or `escalate`.

The right answer needs both tools: the failures started with a deploy that cut a timeout to
3 seconds, so roll it back. Keep that in mind: the real model in this chapter doesn't always
find it.

## The loop in one picture

A **step** is one call to the model. In each step, the harness sends the whole conversation so
far and gets one reply back. What it does next depends only on that reply:

```mermaid
flowchart TD
    Q([question]) --> S[send the conversation<br/>and the tool schemas to the model]
    S --> R{the reply}
    R -->|asks for tools| T[run each tool;<br/>append the results]
    T --> S
    R -->|is text| C{is it a valid answer?}
    C -->|yes| D([done: return the answer])
    C -->|no| F[append why it was refused]
    F --> S
    S -.->|after max_steps calls| X([stop: StepLimit error])
```

There are exactly two ways out: a valid answer, or the step limit. A tool call never ends the
run: after the tools, the model is always asked again.

Over time, one run of the example looks like this:

```mermaid
sequenceDiagram
    participant H as Harness (your code)
    participant M as Model (Ollama)
    participant T as Tools (your functions)
    H->>M: step 1: system, question, tool schemas
    M-->>H: tool call: error_rate(checkout)
    H->>T: error_rate("checkout")
    T-->>H: "12.0% of requests failing..."
    Note over H: append the call and the result to the conversation
    H->>M: step 2: system, question, call, result, tool schemas
    M-->>H: text: {"cause": "...", "action": "scale_up"}
    Note over H: check the answer: valid, so stop
```

The model and the tools never talk to each other. Everything goes through the harness, which is
why the harness is where you check, limit, log and approve.

## What "registering a tool" means

Registering a tool does two separate things:

1. **The harness keeps a name → function table.** `{"error_rate": error_rate, ...}`. When a
   reply asks for `error_rate`, the harness looks the name up and calls the function. The code
   stays in your process and runs with your permissions.
2. **The model gets a description, as text, in every request.** A JSON schema: the name, one
   sentence of description, and the parameters:

```json
{"type": "function", "function": {
  "name": "error_rate",
  "description": "Share of failing requests for a service.",
  "parameters": {"type": "object",
                 "properties": {"service": {"type": "string", "enum": ["checkout", "search"]}},
                 "required": ["service"]}}}
```

What follows from that:

- **The model never sees your code.** The description is all it knows about the tool. A vague
  description gives vague tool use: it is a prompt, not documentation.
- **The model can't run anything.** It can only ask. Whether the call happens, with which
  arguments, is decided by the harness.
- **The schema constrains the request.** The `enum` lists the services that exist, so the model
  is steered away from inventing one. If it does anyway, the harness must still check (below).
- **Tools cost tokens on every step.** The model keeps nothing between steps, so the schemas are
  sent each time. Here, the first request is 91 tokens without the two schemas and 268 with
  them. Twenty tools with long descriptions can cost more than the conversation.

## One step, in full

`SHOW_HTTP=on` prints what the harness sends and what comes back:

```bash
SHOW_HTTP=on THINK=on python3 foundations/harness.py
```

This is a real run with `qwen3:1.7b`, cut down: the tool schemas are replaced by `[2 tool
schemas]` and the model's reasoning by `"..."`.

**Step 1, request.** The instructions, the question, and the tools:

```json
{"model": "qwen3:1.7b",
 "messages": [
  {"role": "system", "content": "You are an on-call assistant. Check the service with the tools before answering.\nWhen you know the cause, reply with only a JSON object:\n{\"cause\": \"<one sentence>\", \"action\": \"rollback\" | \"scale_up\" | \"escalate\"}"},
  {"role": "user", "content": "Checkout has been failing since about 14:00. What should we do?"}],
 "tools": [2 tool schemas],
 "think": true, "options": {"temperature": 0}}
```

**Step 1, reply.** No text. A request to call a tool, with arguments:

```json
{"role": "assistant", "content": "", "thinking": "...",
 "tool_calls": [{"function": {"name": "error_rate", "arguments": {"service": "checkout"}}}]}
```

**Between the steps, the harness works.** It looks up `error_rate`, calls
`error_rate(service="checkout")`, and appends two messages: the model's reply, and the result.

**Step 2, request.** The same request, with the list two messages longer:

```json
 "messages": [
  {"role": "system", "content": "You are an on-call assistant. ..."},
  {"role": "user", "content": "Checkout has been failing since about 14:00. What should we do?"},
  {"role": "assistant", "content": "", "thinking": "...",
   "tool_calls": [{"function": {"name": "error_rate", "arguments": {"service": "checkout"}}}]},
  {"role": "tool", "tool_name": "error_rate", "content": "12.0% of requests failing in the last 15 minutes"}],
 "tools": [2 tool schemas]
```

**Step 2, reply.** Text, meant as the answer:

```json
{"role": "assistant", "content": "{\"cause\": \"12% of requests failing in the last 15 minutes for checkout service\", \"action\": \"scale_up\"}", "thinking": "..."}
```

The harness checks it, it is valid, and the run ends. The conversation, step by step:

| # | Role | Written by | Added |
|---|---|---|---|
| 1 | `system` | you, the developer: the instructions | before step 1 |
| 2 | `user` | the engineer: the question | before step 1 |
| 3 | `assistant` | the model: a tool call | after step 1 |
| 4 | `tool` | the harness: the function's result | after step 1 |
| 5 | `assistant` | the model: the answer | after step 2 |

That list is the agent's whole memory during the run. When the run ends, it is gone, unless
the harness stores it.

## What the model does in a step

Under the JSON, the model reads a single text and writes a continuation. Ollama builds that
text from the request with the model's **chat template** (`ollama show qwen3:1.7b --template`
prints it). For step 2 of the run above, it is, shortened:

```text
<|im_start|>system
You are an on-call assistant. Check the service with the tools before answering. [...]

# Tools
You may call one or more functions to assist with the user query.
You are provided with function signatures within <tools></tools> XML tags:
<tools>
{"type": "function", "function": {"name": "error_rate", "description": "Share of failing requests for a service.", [...]}}
{"type": "function", "function": {"name": "recent_deploys", [...]}}
</tools>
For each function call, return a json object with function name and arguments within <tool_call></tool_call> XML tags:
<tool_call>
{"name": <function-name>, "arguments": <args-json-object>}
</tool_call><|im_end|>
<|im_start|>user
Checkout has been failing since about 14:00. What should we do? /think<|im_end|>
<|im_start|>assistant
<think>[the reasoning from step 1]</think>
<tool_call>
{"name": "error_rate", "arguments": {"service": "checkout"}}
</tool_call><|im_end|>
<|im_start|>user
<tool_response>
12.0% of requests failing in the last 15 minutes
</tool_response><|im_end|>
<|im_start|>assistant
```

The text ends where the model's reply should begin, and the model writes from there. So:

- **The tool schemas are part of the system prompt.** "Registering a tool" is, for the model,
  a paragraph of instructions.
- **A tool call is text the model writes** in a format it was trained on: a `<tool_call>`
  block with JSON inside. Ollama spots the block, parses it, and returns it as `tool_calls`
  instead of `content`. A malformed block is just text, and the harness sees no call.
- **A tool result is another message the model reads**, here as a `user` turn in a
  `<tool_response>` block. The model can't tell a real result from text that only looks like one.
- **Reasoning is more text, written first.** With `think` on, the model first writes inside a
  `<think>` block. Ollama returns that as `thinking`. Writing it changes what the model writes
  next, which is the point, but nothing in it runs or gets checked. Then it writes either a
  tool call or the answer.
- **Nothing carries over between steps.** Each step re-reads the whole text from the top. The
  model "remembers" the first tool result only because the harness sends it again.

Here is the reasoning from step 1 of the run, cut short (it is about 450 words). Then comes the
tool call:

```text
thinking  [...] First, I need to check the error rate for the checkout service. If the error rate is
          high, that might indicate a problem. [...] If the error rate is high, rollback might be
          needed. But since we don't have the actual data, maybe we can't determine the cause yet.
calls     error_rate({'service': 'checkout'})
```

And from step 2, before the answer:

```text
thinking  [...] The error rate is 12%, which is a moderate level. [...] Given the information, the
          best action is to scale up to handle the current load and prevent more failures.
answer    {"cause": "12% of requests failing in the last 15 minutes for checkout service", "action": "scale_up"}
```

This pattern is called **ReAct**: reason, act (call a tool), observe the result, and repeat
until there is an answer. Nothing in the code says "ReAct": it is the loop, with the model
choosing the next tool each step. Each framework's default agent is this loop (PydanticAI's
`Agent`, LangGraph's `create_react_agent`, Flink Agents' `ReActAgent`).

The reasoning shows *why* the model chose what it did, which is what you need when you fix a
prompt. It is not a check: here the model thought about a rollback, never looked at the
deploys, and answered `scale_up`. Thinking also makes every step several times slower, which is
why the harness turns it off unless `THINK=on`.

## What a tool result does to the loop

A tool result is the harness's way of giving the model new information, and it shapes the run
in four ways:

- **It always leads to another step.** After running tools, the harness calls the model again.
  Only the model's next reply can end the run, so a tool can't "return the answer".
- **It is the only data the model gets.** If the result is wrong, empty or misleading, the
  answer will be too. What a tool returns, and how it says it, is as much a part of the design
  as the prompt.
- **A failure is a result too.** If the function raises, or the model passes an unknown service,
  the harness returns the error as text (`error: unknown tool or service 'payments'`). The model
  reads it on the next step and can try again. The run doesn't crash.
- **It makes every later step bigger.** Each result stays in the list and is sent again in every
  following step. Long results fill the model's context window (Ollama's default for this model
  is 4,096 tokens) and the start of the conversation is cut, without an error.

Because a model can keep asking for tools forever, the loop has a **step limit**: after
`max_steps` model calls without a valid answer, it gives up with an error.

## When the run is done

When a reply has no tool calls, the harness treats it as the answer and checks it: it must be
JSON, with a string `cause` and one of the three actions. A failed check is not an error for
the caller. The reason goes back to the model as a new `user` message
(`Invalid answer: the reply is not a JSON object. ...`), and the loop takes another step.

This is what frameworks call **structured output**: a schema, a validator, and a retry with the
reason. The check is about the *shape* of the answer, not whether it is right. The run above
passed it with the wrong action.

## The code

With the picture in mind, the code is short. Each part matches a box in the flowchart.

**The tools and their schemas** (registering a tool):

<!-- excerpt: ../foundations/harness.py#error_rate,recent_deploys,TOOLS,tool_schema,TOOL_SCHEMAS -->
```python
def error_rate(service: str) -> str:
    return f"{ERROR_RATES[service]:.1%} of requests failing in the last 15 minutes"


def recent_deploys(service: str) -> str:
    return DEPLOYS[service]


TOOLS = {"error_rate": error_rate, "recent_deploys": recent_deploys}


def tool_schema(name: str, description: str) -> dict:
    service = {"type": "string", "enum": sorted(ERROR_RATES)}
    parameters = {"type": "object", "properties": {"service": service}, "required": ["service"]}
    return {"type": "function", "function": {"name": name, "description": description, "parameters": parameters}}


TOOL_SCHEMAS = [
    tool_schema("error_rate", "Share of failing requests for a service."),
    tool_schema("recent_deploys", "Deploys to a service in the last 24 hours."),
]
```

**What counts as done** (the "is it a valid answer?" box):

<!-- excerpt: ../foundations/harness.py#INSTRUCTIONS,ACTIONS,validate -->
```python
INSTRUCTIONS = """You are an on-call assistant. Check the service with the tools before answering.
When you know the cause, reply with only a JSON object:
{"cause": "<one sentence>", "action": "rollback" | "scale_up" | "escalate"}"""


ACTIONS = {"rollback", "scale_up", "escalate"}


def validate(content: str) -> dict:
    """Parse and check the final answer; the error message goes back to the model."""
    text = content.strip().strip("`").removeprefix("json").strip()  # models often wrap JSON in a code fence
    try:
        answer = json.loads(text)
    except json.JSONDecodeError:
        raise ValueError("the reply is not a JSON object") from None
    if not isinstance(answer, dict) or not isinstance(answer.get("cause"), str):
        raise ValueError('"cause" must be a string')
    if answer.get("action") not in ACTIONS:
        raise ValueError(f'"action" must be one of {sorted(ACTIONS)}')
    return answer
```

**One step** (the "send to the model" box): one HTTP call, with the whole conversation:

<!-- excerpt: ../foundations/harness.py#request_body,ollama -->
```python
def request_body(messages: list[Message], schemas: list[dict] = TOOL_SCHEMAS) -> dict:
    """Everything the model gets in one step: the whole conversation, plus every tool's schema."""
    return {"model": MODEL, "messages": messages, "tools": schemas, "stream": False,
            "think": THINK, "options": {"temperature": 0}}


def ollama(messages: list[Message], schemas: list[dict] = TOOL_SCHEMAS) -> Message:
    body = request_body(messages, schemas)
    request = urllib.request.Request(f"{OLLAMA_URL}/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.load(response)["message"]
```

**The loop.** `run_tool` is the "run each tool" box, `run_agent` is everything else. The
`approve` parameter is for the [next chapter](agent-control.md):

<!-- excerpt: ../foundations/harness.py#run_tool,run_agent -->
```python
def run_tool(name: str, arguments: dict | str, tools: dict = TOOLS, approve: Approve | None = None) -> str:
    """Run one tool call. A failure becomes text for the model, not an exception."""
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else arguments
        if approve is not None:  # a person decides before the tool runs (see escalation.py)
            allowed, why = approve(name, args)
            if not allowed:
                return f"not done: the on-call engineer said no ({why}). Don't retry it."
        return tools[name](**args)
    except KeyError as e:
        return f"error: unknown tool or service {e}"
    except Exception as e:  # the model may pass wrong arguments: tell it, let it retry
        return f"error: {type(e).__name__}: {e}"


def run_agent(question: str, model: Model = ollama, max_steps: int = 8, tools: dict = TOOLS,
              approve: Approve | None = None, instructions: str = INSTRUCTIONS) -> tuple[dict, list[Message]]:
    messages: list[Message] = [{"role": "system", "content": instructions}, {"role": "user", "content": question}]
    for _ in range(max_steps):
        reply = model(messages)
        messages.append(reply)
        calls = reply.get("tool_calls") or []
        if calls:  # the model wants data: run every tool, append the results, ask again
            for c in calls:
                name, arguments = c["function"]["name"], c["function"]["arguments"]
                messages.append({"role": "tool", "tool_name": name, "content": run_tool(name, arguments, tools, approve)})
            continue
        try:  # no tool calls: this is meant to be the answer
            if not any(m["role"] == "tool" for m in messages):
                raise ValueError("you answered without checking the service; call the tools first")
            return validate(reply.get("content", "")), messages
        except ValueError as e:
            messages.append({"role": "user", "content": f"Invalid answer: {e}. Reply with only the JSON object."})
    raise StepLimit(f"no valid answer after {max_steps} model calls")
```

Three decisions in this code come back in every framework:

- **A failing tool is a message, not a crash.**
- **The answer is checked, and a failed check is fed back.**
- **There is a step limit.** Without one, you pay for every call of a model that never
  finishes.

## Run it

```bash
python3 foundations/harness.py                  # local Ollama, qwen3:1.7b
THINK=on python3 foundations/harness.py         # print the model's reasoning at each step
SHOW_HTTP=on python3 foundations/harness.py     # print each request and reply
MODEL=scripted python3 foundations/harness.py   # offline: canned replies, shows every path
uvx pytest foundations/                         # 13 tests, no model (3 need Docker)
```

The scripted run goes through every path: two tool calls, an answer that is not JSON and is
sent back, and a valid answer:

```text
user      Checkout has been failing since about 14:00. What should we do?
model     calls error_rate({'service': 'checkout'})
  tool    error_rate -> 12.0% of requests failing in the last 15 minutes
model     calls recent_deploys({'service': 'checkout'})
  tool    recent_deploys -> v2.4.1 at 14:02: payment client timeout lowered from 30s to 3s
model     The deploy lowered a timeout; roll it back.
user      Invalid answer: the reply is not a JSON object. Reply with only the JSON object.
model     {"cause": "v2.4.1 lowered the payment timeout to 3s", "action": "rollback"}

answer after 4 model calls: {'cause': 'v2.4.1 lowered the payment timeout to 3s', 'action': 'rollback'}
```

## What the real model did

The first version of the loop had no "tools first" rule. With `qwen3:1.7b` at temperature 0 and
thinking off, the model answered straight away, without a single tool call, and the answer
passed the check:

```text
user      Checkout has been failing since about 14:00. What should we do?
model     {"cause": "Checkout has been failing since about 14:00. The error rate for the service is high.", "action": "escalate"}
```

The JSON is valid and "escalate" is an allowed action, but "the error rate is high" was never
checked. **A schema checks the shape of an answer, not where it came from.** So the loop now
refuses an answer until at least one tool has run (the `if not any(...)` line):

```text
user      Checkout has been failing since about 14:00. What should we do?
model     {"cause": "Checkout has been failing since about 14:00. The error rate for the service is high.", "action": "escalate"}
user      Invalid answer: you answered without checking the service; call the tools first. Reply with only the JSON object.
model     calls error_rate({'service': 'checkout'})
  tool    error_rate -> 12.0% of requests failing in the last 15 minutes
model     {"cause": "Checkout has been failing since about 14:00. The error rate for the service is 12.0% in the last 15 minutes.", "action": "scale_up"}
```

Now the cause quotes real data, but the model stopped after one tool, as it did with thinking
on. It never looked at the deploy that lowered the timeout. The harness can force steps and
shapes. It can't force good judgment. That takes a better prompt, a bigger model, a workflow
that always gathers the same context before asking (the
[LangGraph capstone](../langgraph/docs/15-incident-response.md) does this), and evals that
measure how often the answer is right ([Evaluating agents](evaluation/02-error-analysis.md)).

## Try it

- Run with `SHOW_HTTP=on` and count how the request grows from step to step.
- Make the `error_rate` description vague ("Gets data.") and run again. Does the model still
  call it with the right argument?
- Change `INSTRUCTIONS` so the model must check both tools before answering. Does
  `qwen3:1.7b` follow it? Enforce it in `run_agent` instead, and compare.
- Set `max_steps=2` and run against the real model. Read the `StepLimit` error, and decide what
  a caller should do with it.

The next chapter adds tools that act on a system, and code the model writes:
[Controlling what an agent may do](agent-control.md).
