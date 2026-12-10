# The agent loop: how an agent works

An "agent" is a language model called in a loop by ordinary code. The model only turns text into
more text. It can't check a service, read a database or remember anything between calls. The
code around it, the **harness**, does all of that. Agent frameworks wrap this loop and add
what it leaves out; this chapter needs none of them.

This chapter takes one small agent apart: what one step is, what happens when the model "calls a
tool", and what the result does to the loop. The code is one file of plain Python with no
framework, where the loop itself is under 40 lines: [`foundations/harness.py`](../foundations/harness.py).

**To follow along** you need only `python3` and [Ollama](https://ollama.com) with `qwen3:1.7b`
(`ollama pull qwen3:1.7b`), or nothing at all with `MODEL=scripted`, which replays canned replies.
[Part II](getting-started.md) sets up the framework projects; this chapter doesn't need it.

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

A **step** (or iteration) is one call to the model. In each step, the harness sends the whole conversation so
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
    participant M as Model (via its API)
    participant T as Tools (your functions)
    H->>M: step 1: system, question, tool schemas
    M-->>H: tool call: error_rate(checkout)
    H->>T: error_rate("checkout")
    T-->>H: "12.0% of requests failing..."
    Note over H: append the call and the result to the conversation
    H->>M: step 2: system, question, call, result, tool schemas
    M-->>H: text: {"cause": "...", "action": "..."}
    Note over H: check the answer: valid, so stop
```

The model and the tools never talk to each other. Everything goes through the harness, which is
why the harness is where you check, limit, log and approve.

## The parts of a ReAct agent

The loop above is the most common agent design, called **ReAct**, short for *reason and act*.
The model reasons about what it knows, acts by asking for a tool, observes the result, and
repeats until it can answer. The words this chapter uses from here on:

| Concept | What it is |
|---|---|
| **Model** (LLM) | turns text into more text. It keeps no state between calls, and can't reach anything outside the text it is given. |
| **Model API** | the HTTP interface to the model. The de facto standard is Chat Completions: messages in, one message out. |
| **Harness** | the ordinary code around the model. It builds what the model reads, calls the model, runs tools, checks answers and enforces the budgets. |
| **Agent** | the model and the harness together: a model called in a loop, choosing the next action from what it has seen so far. |
| **Instructions** (system prompt) | the developer's text: the agent's role, its rules and the answer format. Sent first, in every step. |
| **Tool** | a function the harness runs on the model's behalf. A reply that asks for one is a **tool call** (an *action*). |
| **Tool schema** | a tool's name, description and parameters as JSON: all the model knows about a tool. |
| **Step** (iteration) | one call to the model, and what the harness does with the reply. |
| **Observation** | the result of a tool call, or its error, added for the next step. |
| **Final answer** | a reply with no tool call. The harness checks it before accepting it. |

The rest are defined where they first appear. The next chapter, [Context](agent-context.md), adds
the words for long runs: scratchpad, context window, compaction, context poisoning. All of them
are in the [glossary](glossary.md).

## The loop in code

With the picture in mind, the code is short. Each part matches a box in the flowchart.
`run_tool` is the "run each tool" box; `run_agent` is everything else. Two parameters are for
later chapters: `context`, which chooses what the model sees ([Context](agent-context.md)), and
`approve`, which asks a person first ([Controlling what an agent may do](agent-control.md)):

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


def run_agent(question: str, model: Model = chat_completion, max_steps: int = 8, tools: dict = TOOLS,
              approve: Approve | None = None, instructions: str = INSTRUCTIONS,
              context: Callable[[list[Message]], list[Message]] = lambda m: m,
              check: Callable[[str], dict] = validate, require_tool: bool = True) -> tuple[dict, list[Message]]:
    messages: list[Message] = [{"role": "system", "content": instructions}, {"role": "user", "content": question}]
    for _ in range(max_steps):  # the budget: at most max_steps model calls
        reply = model(context(messages))  # the full record stays here; the model sees what context() keeps
        messages.append(reply)
        calls = reply.get("tool_calls") or []
        if calls:  # the model wants data: run every tool, append the results, ask again
            for c in calls:
                name, arguments = c["function"]["name"], c["function"]["arguments"]
                result = run_tool(name, arguments, tools, approve)
                messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "name": name, "content": result})
            continue
        try:  # no tool calls: this is meant to be the answer
            if require_tool and not any(m["role"] == "tool" for m in messages):
                raise ValueError("you answered without checking the service; call the tools first")
            return check(reply.get("content") or ""), messages
        except ValueError as e:
            messages.append({"role": "user", "content": f"Invalid answer: {e}. Reply with only the JSON object."})
    raise StepLimit(f"no valid answer after {max_steps} model calls")
```

Three decisions in this code matter in any agent, and the next sections explain each:

- **A failing tool is a message, not a crash.**
- **The answer is checked, and a failed check is fed back.**
- **There is a step limit.** Without one, you pay for every call of a model that never
  finishes.

The helpers it calls (`model`, here `chat_completion`; `check`, here `validate`; and the tools)
come in the sections below. The whole file is in the appendix.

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
  is steered away from inventing one. If it does anyway, the harness must still check: the
  `KeyError` in `run_tool` above.
- **Tools cost tokens on every step.** The model keeps nothing between steps, so the schemas are
  sent each time. Here, the first request is 91 tokens without the two schemas and 268 with
  them. Twenty tools with long descriptions can cost more than the conversation.

The tools here are functions in the harness's own process. Tools served by another process or
service connect through **MCP**, the Model Context Protocol; the loop stays the same, but who wrote
the tool changes what you can trust ([Tools from somewhere else](agent-control.md#tools-from-somewhere-else-mcp)).

## Talking to the model: the API

The harness reaches the model through one HTTP call per step:
`POST {BASE_URL}/chat/completions`. This is OpenAI's **Chat Completions API**. It has become the
de facto standard: local servers (Ollama, vLLM, llama.cpp's server, LM Studio) and many hosted
providers accept the same request. So the same harness runs against any of them by changing
three settings:

```bash
python3 foundations/harness.py                                          # Ollama on this machine
BASE_URL=https://api.example.com/v1 API_KEY=... MODEL=... python3 foundations/harness.py
```

It is a *chat* API: a list of messages with roles goes in, one message comes out. The server turns
the list into the model's prompt and parses tool calls out of the reply, because it knows each
model's prompt format ([what the model does in a step](#what-the-model-does-in-a-step) shows that
prompt). The older *text completion* API (`/v1/completions`) took a string and continued it.

Chat Completions is not the only chat API. The others carry the same content (instructions,
turns, tool schemas, tool calls, tool results) in different shapes:

| API | Served by | What differs for a harness |
|---|---|---|
| OpenAI Chat Completions (`/chat/completions`) | OpenAI; Ollama, vLLM, llama.cpp, LM Studio; many providers' compatible endpoints | the reference: messages with roles, `tool_calls` with JSON-string arguments, `tool` messages with a `tool_call_id` |
| OpenAI Responses (`/responses`) | OpenAI | newer: input and output are lists of typed items; the server can keep the conversation and run built-in tools itself |
| Anthropic Messages (`/v1/messages`) | Anthropic, and cloud platforms that host its models | the instructions are a separate `system` field; tool calls and results are `tool_use` and `tool_result` blocks inside messages |
| Google Gemini (`generateContent`) | Google | `contents` made of `parts`; a tool call is a `functionCall` part |
| Ollama native (`/api/chat`) | Ollama | arguments as JSON objects, a `think` switch and a `thinking` field |

Anthropic and Google also offer OpenAI-compatible endpoints, with some features missing. The
loop doesn't change between APIs: only building the request (`request_body`) and reading the
reply (`chat_completion`) do, and an adapter per API is one of the first things an agent
framework provides. Reasoning is the least standard part: the request parameter
(`reasoning_effort` here) and the reply field (`reasoning` in Ollama, `reasoning_content` in some
other servers) vary, and some hosted models return only a summary of their reasoning, or none.

## One step, in full

`SHOW_HTTP=on` prints what the harness sends and what comes back:

```bash
SHOW_HTTP=on THINK=on python3 foundations/harness.py
```

This is a real run with `qwen3:1.7b` through Ollama, cut down: the tool schemas are replaced by
`[2 tool schemas]` and the model's reasoning by `"..."`.

**Step 1, request.** The instructions, the question, and the tools:

```json
{"model": "qwen3:1.7b",
 "messages": [
  {"role": "system", "content": "You are an on-call assistant. Check the service with the tools before answering.\nWhen you know the cause, reply with only a JSON object:\n{\"cause\": \"<one sentence>\", \"action\": \"rollback\" | \"scale_up\" | \"escalate\"}"},
  {"role": "user", "content": "Checkout has been failing since about 14:00. What should we do?"}],
 "tools": [2 tool schemas],
 "temperature": 0, "reasoning_effort": "medium"}
```

**Step 1, reply.** No text. A request to call a tool, with arguments:

```json
{"role": "assistant", "content": "", "reasoning": "...",
 "tool_calls": [{"id": "call_cojsthd9", "type": "function",
                 "function": {"name": "error_rate", "arguments": "{\"service\":\"checkout\"}"}}]}
```

**Between the steps, the harness works.** It looks up `error_rate`, calls
`error_rate(service="checkout")`, and appends two messages: the model's reply, and the result,
tagged with the call's `id` so the model can tell which call it answers.

**Step 2, request.** The same request, with the list two messages longer:

```json
 "messages": [
  {"role": "system", "content": "You are an on-call assistant. ..."},
  {"role": "user", "content": "Checkout has been failing since about 14:00. What should we do?"},
  {"role": "assistant", "content": "",
   "tool_calls": [{"id": "call_cojsthd9", "type": "function",
                   "function": {"name": "error_rate", "arguments": "{\"service\":\"checkout\"}"}}]},
  {"role": "tool", "tool_call_id": "call_cojsthd9", "content": "12.0% of requests failing in the last 15 minutes"}],
 "tools": [2 tool schemas]
```

**Step 2, reply.** Text, meant as the answer:

```json
{"role": "assistant", "content": "{\"cause\": \"12% of requests failing in the last 15 minutes\", \"action\": \"rollback\"}", "reasoning": "..."}
```

The harness checks it, it is valid, and the run ends. Note what the step 2 request did *not*
carry: the reasoning from step 1. A Chat Completions request has no field for it, so the model
reasons again from scratch in every step. The conversation, step by step:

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

Under the JSON, the model reads a single text and writes a continuation. The model server
builds that text from the request with the model's **chat template**. Every chat model has one,
and the markers differ between model families, but the idea is the same. Here, Ollama and
`qwen3` (`ollama show qwen3:1.7b --template` prints it). For step 2 of the run above, the text
is, shortened:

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
  block with JSON inside. The server spots the block, parses it, and returns it as `tool_calls`
  instead of `content`. A malformed block is just text, and the harness sees no call.
- **A tool result is another message the model reads**, here as a `user` turn in a
  `<tool_response>` block. The model can't tell a real result from text that only looks like one.
- **Reasoning is more text, written first.** With `think` on, the model first writes inside a
  `<think>` block. The server returns that as `reasoning`. Writing it changes what the model writes
  next, which is the point, but nothing in it runs or gets checked. Then it writes either a
  tool call or the answer.
- **Nothing carries over between steps.** Each step re-reads the whole text from the top. The
  model "remembers" the first tool result only because the harness sends it again.

Here is the reasoning from step 1 of the run, cut short (it is about 300 words). Then comes the
tool call:

```text
reasoning  [...] There are two functions: one that checks the error rate for a service (error_rate)
           and another that shows recent deploys (recent_deploys). [...] So the correct action here
           is to call the error_rate function to get the current status.
calls      error_rate({"service":"checkout"})
```

And from step 2, before the answer (about 500 words):

```text
reasoning  [...] The recent_deploys function could show if there were any recent deployments that
           might have caused the issue. However, the user hasn't provided any deployment
           information [...] Given that the error rate is 12%, which is a moderate level, the
           assistant might recommend rolling back the service to fix the issue. But the assistant
           can't actually roll back without knowing the cause. [...]
answer     {"cause": "12% of requests failing in the last 15 minutes", "action": "rollback"}
```

That is the ReAct pattern in one run: reason, act, observe, reason, answer. Nothing in the code
says "ReAct": it is the loop, with the model choosing the next action in each step.

The reasoning shows *why* the model chose what it did, which is what you need when you fix a
prompt. It is not a check. Here the action is right, `rollback`, but for the wrong reason: the
model noticed that `recent_deploys` could explain the failure, then waited for the *user* to
provide deployment information instead of calling the tool. The cause it gives is only the error
rate. A check on the action alone would count this run as correct. Thinking also makes every step
several times slower, which is why the harness turns it off unless `THINK=on`.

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
  is 4,096 tokens) and the start of the conversation is cut, without an error. [Context](agent-context.md) is about that.

Because a model can keep asking for tools forever, the loop has a **step limit**: after
`max_steps` model calls without a valid answer, it gives up with an error.

## When the run is done

When a reply has no tool calls, the harness treats it as the answer and checks it: it must be
JSON, with a string `cause` and one of the three actions. A failed check is not an error for
the caller. The reason goes back to the model as a new `user` message
(`Invalid answer: the reply is not a JSON object. ...`), and the loop takes another step.

This is **structured output**: a schema, a validator, and a retry with the reason. The check is about the *shape* of the answer, not whether it is right. The run above
passed it with the wrong action.

The check, and the instructions that ask for the format:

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

## Run it

```bash
python3 foundations/harness.py                  # local Ollama, qwen3:1.7b
BASE_URL=... API_KEY=... MODEL=... python3 foundations/harness.py   # any Chat Completions server
THINK=on python3 foundations/harness.py         # print the model's reasoning at each step
SHOW_HTTP=on python3 foundations/harness.py     # print each request and reply
MODEL=scripted python3 foundations/harness.py   # offline: canned replies, shows every path
uvx pytest foundations/                         # 28 tests, no model (3 need Docker)
```

The scripted run goes through every path: two tool calls, an answer that is not JSON and is
sent back, and a valid answer:

```text
user      Checkout has been failing since about 14:00. What should we do?
model     calls error_rate({"service": "checkout"})
  tool    error_rate -> 12.0% of requests failing in the last 15 minutes
model     calls recent_deploys({"service": "checkout"})
  tool    recent_deploys -> v2.4.1 at 14:02: payment client timeout lowered from 30s to 3s
model     The deploy lowered a timeout; roll it back.
user      Invalid answer: the reply is not a JSON object. Reply with only the JSON object.
model     {"cause": "v2.4.1 lowered the payment timeout to 3s", "action": "rollback"}

answer after 4 model calls: {'cause': 'v2.4.1 lowered the payment timeout to 3s', 'action': 'rollback'}
```

## What the real model did

The first version of the loop had no "tools first" rule. With `qwen3:1.7b` at temperature 0 and
reasoning off, the model answered straight away, without a single tool call, and the answer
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
model     calls error_rate({"service":"checkout"})
  tool    error_rate -> 12.0% of requests failing in the last 15 minutes
model     {"cause": "Checkout has been failing since about 14:00. The error rate for the service is 12.0%.", "action": "scale_up"}
```

Now the cause quotes real data, but the model stopped after one tool, as it did with reasoning
on. It never looked at the deploy that lowered the timeout, and without reasoning it picked
`scale_up`. The harness can force steps and
shapes. It can't force good judgment. That takes a better prompt, a bigger model, a fixed
workflow that always gathers the same context before asking the model, and evals that measure
how often the answer is right ([Evaluating agents](evaluation/02-error-analysis.md)).

## Try it

- Run with `SHOW_HTTP=on` and count how the request grows from step to step.
- Make the `error_rate` description vague ("Gets data.") and run again. Does the model still
  call it with the right argument?
- Change `INSTRUCTIONS` so the model must check both tools before answering. Does
  `qwen3:1.7b` follow it? Enforce it in `run_agent` instead, and compare.
- Set `max_steps=2` and run against the real model. Read the `StepLimit` error, and decide what
  a caller should do with it.

The next chapter is about long runs, and what the model sees of them: [Context](agent-context.md).
