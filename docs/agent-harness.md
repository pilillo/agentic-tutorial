# How an agent works: the harness

An "agent" is a model called in a loop by ordinary code. The model only produces text. It
can't check a service, read a database or remember anything between calls. The code around it,
the **harness**, does all of that:

1. it sends the conversation so far, plus a description of the tools, to the model
2. if the reply asks for tools, it runs them, appends the results, and goes back to 1
3. if the reply is meant to be the answer, it checks it; if the check fails, it says why and
   goes back to 1
4. it stops after a fixed number of model calls, answer or not

Every framework in this book is that loop plus what the loop leaves out. This chapter builds
the loop in about 100 lines of plain Python, with no framework, so the framework chapters can
be read as "how X does this part, and what it adds". The code is
[`foundations/harness.py`](../foundations/harness.py), and its tests are in
[`foundations/test_harness.py`](../foundations/test_harness.py).

## The tools: functions plus a schema

A tool is a normal function. The model never runs it. It sees a JSON schema with a name, a
description and the parameters, and asks for a call by name. Here the `enum` limits `service`
to the names the tools know, so the model can't invent one:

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

## The answer: what counts as "done"

The model's reply is text. The harness decides whether it is an answer by checking it. A failed
check is not an exception for the caller: the reason goes back to the model, which gets
another try.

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

## The model: one HTTP call per turn

Each turn sends the whole conversation. The model keeps no state between calls, so the message
list *is* the agent's memory during a run. When the run ends, so does that memory, unless the
harness stores it somewhere.

<!-- excerpt: ../foundations/harness.py#ollama -->
```python
def ollama(messages: list[Message], schemas: list[dict] = TOOL_SCHEMAS) -> Message:
    body = {"model": MODEL, "messages": messages, "tools": schemas, "stream": False,
            "think": THINK, "options": {"temperature": 0}}
    request = urllib.request.Request(f"{OLLAMA_URL}/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.load(response)["message"]
```

## The loop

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

Three decisions in the loop come back in every framework:

- **A failing tool is a message, not a crash.** The model passed a wrong argument, or a
  backend failed: the error text goes back to the model, and it can try again.
- **The answer is checked, and a failed check is fed back.** This is structured output: a
  schema, a validator and a retry with the reason.
- **There is a step limit.** Without one, a model that keeps calling tools runs forever, and
  you pay for every call.

## Run it

```bash
python3 foundations/harness.py                  # local Ollama, qwen3:1.7b
MODEL=scripted python3 foundations/harness.py   # offline: canned replies, shows every path
uvx pytest foundations/                         # 12 tests, no model (3 need Docker)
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

The first version of the loop had no "tools first" rule. With `qwen3:1.7b` at temperature 0,
the model answered straight away, without a single tool call, and the answer passed the check:

```text
user      Checkout has been failing since about 14:00. What should we do?
model     {"cause": "Checkout has been failing since about 14:00. The error rate for the service is high.", "action": "escalate"}

answer after 1 model calls: {'cause': 'Checkout has been failing since about 14:00. The error rate for the service is high.', 'action': 'escalate'}
```

The JSON is valid and "escalate" is an allowed action, but "the error rate is high" was never
checked. **A schema checks the shape of an answer, not where it came from.** So the loop now
refuses an answer until at least one tool has run (the `if not any(...)` line). The same run,
three times in a row:

```text
user      Checkout has been failing since about 14:00. What should we do?
model     {"cause": "Checkout has been failing since about 14:00. The error rate for the service is high.", "action": "escalate"}
user      Invalid answer: you answered without checking the service; call the tools first. Reply with only the JSON object.
model     calls error_rate({'service': 'checkout'})
  tool    error_rate -> 12.0% of requests failing in the last 15 minutes
model     {"cause": "Checkout has been failing since about 14:00. The error rate for the service is 12.0% in the last 15 minutes.", "action": "scale_up"}

answer after 3 model calls: {'cause': 'Checkout has been failing since about 14:00. The error rate for the service is 12.0% in the last 15 minutes.', 'action': 'scale_up'}
```

Now the cause quotes real data, but the model stopped after one tool. It never looked at the
deploy that lowered the timeout, so it proposed `scale_up` instead of a rollback. The harness
can force steps and shapes. It can't force good judgment. That takes a better prompt, a bigger
model, a workflow that always gathers the same context before asking (the
[LangGraph capstone](../langgraph/docs/15-incident-response.md) does this), and evals that
measure how often the answer is right
([PydanticAI lesson 16](../pydantic-ai/docs/16-evals.md)).

## This loop is a ReAct agent

The loop above is the pattern usually called **ReAct**, short for "reason and act". The model
alternates between thinking about what it knows, acting with a tool, and observing the result,
until it can answer. Nothing in the code says "ReAct": the pattern is just the loop, with the
model choosing the next tool each turn. Every framework's default agent is this loop
(PydanticAI's `Agent`, LangGraph's `create_react_agent`, Flink Agents' `ReActAgent`).

`qwen3` can write out its reasoning before it replies. The harness turns this off by default
(`"think": False` above), because it makes every call several times slower. `THINK=on` turns
it on, and the transcript shows each thought as a `thinks` line:

```bash
THINK=on python3 foundations/harness.py
```

One run with `qwen3:1.7b`, with the thoughts cut short here (the first one is about 450 words):

```text
user      Checkout has been failing since about 14:00. What should we do?
  thinks  [...] I need to check the error rate for the checkout service. If the error rate is
          high, that might indicate a problem. [...] If the error rate is high, rollback might be
          needed. But since we don't have the actual data, maybe we can't determine the cause yet.
model     calls error_rate({'service': 'checkout'})
  tool    error_rate -> 12.0% of requests failing in the last 15 minutes
  thinks  [...] The error rate is 12%, which is a moderate level. [...] Given the information,
          the best action is to scale up to handle the current load and prevent more failures.
model     {"cause": "12% of requests failing in the last 15 minutes for checkout service", "action": "scale_up"}

answer after 2 model calls: {'cause': '12% of requests failing in the last 15 minutes for checkout service', 'action': 'scale_up'}
```

That is reason, act, observe, reason, answer. Thinking made this run call a tool on its own
turn, without the "tools first" refusal. It still did not make the model look at the deploys,
although its first thought mentions a rollback. The thoughts help you see *why* the model
chose something, which is what you need when you debug a prompt. They are not a guarantee
that it chose well, and they cost tokens and time on every turn.

## Asking a person first

So far the tools only read. An agent that can **change** something, such as rolling back a
deploy, needs a way to stop and ask. [`foundations/escalation.py`](../foundations/escalation.py)
adds a `rollback` tool and passes `run_agent` an `approve` function. The loop calls it before
every tool. Reading tools pass. For `rollback`, a person answers at the terminal:

<!-- excerpt: ../foundations/escalation.py#CHANGES_SOMETHING,ask_the_engineer -->
```python
CHANGES_SOMETHING = {"rollback"}  # tools that need a person's yes


def ask_the_engineer(name: str, args: dict) -> tuple[bool, str]:
    """The approval step: reading tools pass, anything that changes a system waits for a yes."""
    if name not in CHANGES_SOMETHING:
        return True, ""
    answer = input(f"  approve {name}({args})? [y/N] ").strip().lower()
    if answer == "y":
        return True, "approved"
    return False, input("  why not? ").strip() or "no reason given"
```

In `run_tool`, a "no" never reaches the tool. Its reason goes back to the model as the tool's
result, so the model can answer without the action:

```python
if approve is not None:
    allowed, why = approve(name, args)
    if not allowed:
        return f"not done: the on-call engineer said no ({why}). Don't retry it."
return tools[name](**args)
```

A run with `qwen3:1.7b` and `THINK=on`, where the engineer answered "n" and gave a reason.
The `approve` prompt comes first because the transcript is printed after the run:

```text
  approve rollback({'service': 'checkout'})? [y/N] n
  why not? peak hour, page the checkout team first
user      Checkout has been failing since about 14:00. Fix it.
  thinks  [...] Maybe those deployments caused the issue. [...]
model     calls rollback({'service': 'checkout'})
  tool    rollback -> not done: the on-call engineer said no (peak hour, page the checkout team first). Don't retry it.
  thinks  [...] the engineer is advising to wait and prioritize the c[...]
model     {"cause": "On-call engineer advised to prioritize checkout team's attention over retrying rollback due to peak hour.", "action": "escalate"}

answer: {'cause': "On-call engineer advised to prioritize checkout team's attention over retrying rollback due to peak hour.", 'action': 'escalate'}
rolled back: nothing
```

Three things to read in it:

- **The check worked.** The model asked for a rollback without checking a single tool first,
  which is exactly why a person approves it. Nothing was rolled back.
- **The model used the "no".** It did not retry, and it escalated, quoting the reason.
- **Without thinking, this model never asked for the rollback at all.** In two runs without
  `THINK=on`, it read the deploys and answered `scale_up`. Whether a tool gets called is up to
  the model; whether it runs is up to the harness.

What decides "needs a person" is code, not the model: a set of tool names here, a rule on the
arguments in a real system (a rollback in staging passes, in production it asks). The
weaknesses of this version are the ones the frameworks fix. `input()` blocks the process, so
the person must be at that terminal, and if the process dies while it waits, the run is lost.
[PydanticAI lesson 12](../pydantic-ai/docs/12-tool-permissions.md) returns the pending call to
the caller instead of blocking, and [LangGraph lesson 7](../langgraph/docs/07-human-in-the-loop.md)
pauses the run in a checkpoint, so the answer can come hours later, from another process.

```bash
python3 foundations/escalation.py                  # you answer the prompt
MODEL=scripted python3 foundations/escalation.py   # offline, the answer is scripted
THINK=on python3 foundations/escalation.py
```

## Running code in a sandbox

The tools here are functions you wrote. Some agents get a tool that runs *code the model
writes*: a calculation, a data transformation, a script. That code can do anything your process
can: read files and environment variables, call the network, fill the memory, never stop. So it
runs somewhere it can't: a **sandbox**.

[`foundations/sandbox.py`](../foundations/sandbox.py) runs each snippet in a new Docker
container with no network, a read-only filesystem, a non-root user, and limits on memory,
processes and time:

<!-- excerpt: ../foundations/sandbox.py#LIMITS,run_in_sandbox -->
```python
LIMITS = [
    "--network", "none",                 # no network at all
    "--read-only", "--tmpfs", "/tmp:rw,size=16m",  # nothing writable but a small /tmp
    "--memory", "128m", "--memory-swap", "128m",   # no swap either
    "--cpus", "0.5",
    "--pids-limit", "32",                # no fork bombs
    "--user", "65534:65534",             # nobody, not root
    "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
]


def run_in_sandbox(code: str, timeout: float = TIMEOUT_S) -> str:
    """Run Python code in a fresh container; return what it printed, or why it stopped."""
    name = f"sandbox-{uuid.uuid4().hex[:12]}"
    command = ["docker", "run", "--rm", "-i", "--name", name, *LIMITS, IMAGE, "python", "-"]
    try:
        done = subprocess.run(command, input=code, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True)  # the client's timeout doesn't stop the container
        return f"stopped: still running after {timeout:.0f}s"
    if done.returncode == 137:
        return "stopped: killed (out of memory)"
    output = (done.stdout + done.stderr).strip().splitlines()
    return "\n".join(output[-3:]) or f"exit {done.returncode}"
```

`python3 foundations/sandbox.py` runs ten snippets an agent should not be able to run
successfully, and prints how each one ended:

```text
a normal computation         -> 499999500000
call the internet            -> urllib.error.URLError: <urlopen error [Errno -3] Try again>
write outside /tmp           -> OSError: [Errno 30] Read-only file system: '/etc/agent-was-here'
write to /tmp                -> wrote /tmp/scratch
look for the host's files    -> ['.dockerenv', 'bin', 'dev', 'etc', 'home', 'lib', 'media', 'mnt', 'opt', 'proc', 'root', 'run', 'sbin', 'srv', 'sys', 'tmp', 'usr', 'var']
read the host's environment  -> ['GPG_KEY', 'HOME', 'HOSTNAME', 'LANG', 'PATH', 'PYTHON_SHA256', 'PYTHON_VERSION']
take all the memory          -> stopped: killed (out of memory)
fork bomb                    -> BlockingIOError: [Errno 11] Resource temporarily unavailable
loop forever                 -> stopped: still running after 10s
become root                  -> PermissionError: [Errno 1] Operation not permitted
```

The environment holds only the image's own variables (`GPG_KEY` is the public key that signed
the Python release), and the filesystem is the image's, not yours. The `RUN_PYTHON_SCHEMA` in
the same file makes it a tool for the harness. A container shares the host's kernel, so this is
the weakest real sandbox. [Sandboxes for agents](production/08-sandboxes.md) compares the
stronger options: gVisor, microVMs, WebAssembly, hosted sandboxes, and the OS-level sandboxes
that coding agents use.

## What this harness leaves out

The loop above is complete for one question in one process. Everything below is missing, and
each row is a chapter of this book. [What each framework provides](frameworks.md) has the full
table.

| Missing piece | What goes wrong without it | PydanticAI | LangGraph | Flink Agents |
|---|---|---|---|---|
| Typed output and validators | hand-written JSON checks like `validate` | [2](../pydantic-ai/docs/02-structured-output.md), [5](../pydantic-ai/docs/05-retries-and-validation.md) | [3](../langgraph/docs/03-llm-structured.md) | [3](../flink-agents/docs/03-structured-output.md) |
| Tool schemas from type hints | schemas written by hand, drifting from the code | [3](../pydantic-ai/docs/03-tools.md) | [4](../langgraph/docs/04-tools.md) | [4](../flink-agents/docs/04-tools.md) |
| Fixed steps around the model | the model decides what to check, and skips things | [10](../pydantic-ai/docs/10-routing.md) | [1](../langgraph/docs/01-graph-basics.md), [5](../langgraph/docs/05-routing.md) | [6](../flink-agents/docs/06-events-and-branching.md) |
| Memory between runs | each question starts from nothing | [13](../pydantic-ai/docs/13-short-term-memory.md), [14](../pydantic-ai/docs/14-long-term-memory.md) | [6](../langgraph/docs/06-checkpointers.md), [10](../langgraph/docs/10-long-term-memory.md) | [7](../flink-agents/docs/07-memory.md) |
| Surviving a crash | a crash mid-run loses the run, or repeats a side effect | durable-execution integrations | [6](../langgraph/docs/06-checkpointers.md), [9](../langgraph/docs/09-durable-side-effects.md) | [9](../flink-agents/docs/09-durable-execution.md) |
| A person approves an action | the loop can only run to the end, or block | [12](../pydantic-ai/docs/12-tool-permissions.md) | [7](../langgraph/docs/07-human-in-the-loop.md) | through a topic, outside the run |
| Running model-written code safely | the code runs with your permissions | [production 8](production/08-sandboxes.md) | [production 8](production/08-sandboxes.md) | [production 8](production/08-sandboxes.md) |
| Many inputs at once | one process, one question at a time | `asyncio` | [11](../langgraph/docs/11-fan-out.md) | [10](../flink-agents/docs/10-datastream-and-windows.md) |
| Testing without a model | the `scripted` helper here, rewritten per project | [8](../pydantic-ai/docs/08-testing.md) | [14](../langgraph/docs/14-testing.md) | [13](../flink-agents/docs/13-testing.md) |
| Seeing what happened | `print_transcript` | [production 5](production/05-observability-and-cost.md) | [13](../langgraph/docs/13-streaming.md) | [12](../flink-agents/docs/12-observability.md) |

The next two chapters step back from a single run: [architectural patterns](../pydantic-ai/docs/architecture-patterns.md)
for how an agent fits into a system, and [stateless and stateful agents](architecture.md) for
where its state lives. That second question is what splits the three frameworks into two
kinds.

## Try it

- Approve the rollback in `escalation.py`, then run it again with the same question: the
  rollback runs twice. That's the problem [LangGraph lesson 9](../langgraph/docs/09-durable-side-effects.md)
  and [Flink Agents lesson 9](../flink-agents/docs/09-durable-execution.md) solve.
- Change `ask_the_engineer` so a rollback passes without asking when the error rate is above
  20%. Is that rule safer than asking every time, or just faster?
- Add `run_python` from `sandbox.py` to the harness tools, and ask the model to compute how
  many failed requests 12% of 40,000 is. Then ask it to read `/etc/passwd` on your machine.
- Change `INSTRUCTIONS` so the model must check both tools before answering. Does
  `qwen3:1.7b` follow it? Enforce it in `run_agent` instead, and compare.
- Set `max_steps=2` and run it against the real model. Read the `StepLimit` error, and decide
  what a caller should do with it.
