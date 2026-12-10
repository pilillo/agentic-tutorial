# Controlling what an agent may do

The tools in [the agent loop](agent-harness.md) only read: an error rate, a list of deploys. The
worst a confused model can do with them is waste a few calls. This chapter is about the two
things that change that, and one that changes whose tools they are:

- **tools that act** on a system, such as a rollback. Here the harness stops and asks a person.
- **code the model writes**, run by a tool. Here the code runs in a sandbox.
- **tools from another process or service**, connected through MCP. Here you decide which
  servers to trust.

Both are added to the same loop, through the same place: `run_tool`, the one function that
stands between the model's request and your system.

## Asking a person first

An agent that can **change** something, such as rolling back a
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

The offline run (`MODEL=scripted`) shows the whole path: the model reads the deploys, asks for
a rollback, the person says no, and the model answers without the action:

```text
user      Checkout has been failing since about 14:00. Fix it.
model     calls recent_deploys({"service": "checkout"})
  tool    recent_deploys -> v2.4.1 at 14:02: payment client timeout lowered from 30s to 3s
model     calls rollback({"service": "checkout"})
  tool    rollback -> not done: the on-call engineer said no (peak hour, page the checkout team first). Don't retry it.
model     {"cause": "v2.4.1 lowered the payment timeout to 3s", "action": "rollback"}

answer: {'cause': 'v2.4.1 lowered the payment timeout to 3s', 'action': 'rollback'}
rolled back: nothing
```

**What the real model did.** Whether `qwen3:1.7b` asks for the rollback at all has changed from
version to version of this harness. An earlier version talked to Ollama through its native API,
with thinking on. There, the model asked for a rollback before checking a single tool, and the
engineer said no. (The approval prompt is printed first because the transcript is printed after
the run.)

```text
  approve rollback({'service': 'checkout'})? [y/N] n
  why not? peak hour, page the checkout team first
user      Checkout has been failing since about 14:00. Fix it.
  thinks  [...] Maybe those deployments caused the issue. [...]
model     calls rollback({'service': 'checkout'})
  tool    rollback -> not done: the on-call engineer said no (peak hour, page the checkout team first). Don't retry it.
  thinks  [...] the engineer is advising to wait and prioritize the c[...]
model     {"cause": "On-call engineer advised to prioritize checkout team's attention over retrying rollback due to peak hour.", "action": "escalate"}
```

The check worked: nothing was rolled back, and the model used the "no". It didn't retry, and it
escalated, quoting the reason.

With the current harness, which uses the Chat Completions API, the same model at temperature 0
never asks for the rollback, with reasoning on or off. It reads the deploys, finds the cause, and
*recommends* the rollback in its answer:

```text
user      Checkout has been failing since about 14:00. Fix it.
model     calls recent_deploys({"service":"checkout"})
  tool    recent_deploys -> v2.4.1 at 14:02: payment client timeout lowered from 30s to 3s
model     {"cause": "Recent deploy v2.4.1 introduced payment client timeout reduction from 30s to 3s, potentially causing failures", "action": "rollback"}
```

Same model, same prompt, same tools: a small change in how the request is sent decided whether
the model tried to act, and whether it checked anything first. That is the case for approval in
the harness. **Whether a tool gets called is up to the model; whether it runs is up to the
harness.**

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

## Tools from somewhere else: MCP

The tools in [the agent loop](agent-harness.md) are functions in the harness's own process. Most real tools live elsewhere: a
ticket system, a database, a cloud API, a colleague's service. The **Model Context Protocol**
(MCP) is the standard way to connect them. Anthropic published it in November 2024; since December
2025 it is a project of the Linux Foundation's
[Agentic AI Foundation](https://www.linuxfoundation.org/press/linux-foundation-announces-the-formation-of-the-agentic-ai-foundation),
and the three frameworks in this book all support it, as do the managed agent platforms.

An **MCP server** offers tools (and, optionally, prompts and readable resources) over JSON-RPC, on
a local process's standard input and output or over HTTP. The harness is the **MCP client**, and
the two messages it needs map exactly onto the two halves of
[registering a tool](agent-harness.md#what-registering-a-tool-means):

- **`tools/list`** returns, for each tool, a name, a description and an `inputSchema`: the same
  three things as the schema above. The harness sends them to the model like its own tools.
- **`tools/call`** with a name and arguments runs the tool on the server and returns its result,
  which the harness appends as the observation.

```json
{"jsonrpc": "2.0", "id": 7, "method": "tools/call",
 "params": {"name": "error_rate", "arguments": {"service": "checkout"}}}

{"jsonrpc": "2.0", "id": 7,
 "result": {"content": [{"type": "text", "text": "12.0% of requests failing in the last 15 minutes"}]}}
```

So the loop doesn't change: the name → function table becomes "name → send `tools/call` to this
server". What changes is who wrote the tool, and that has consequences:

- **The descriptions are prompts written by someone else.** A server's tool descriptions go into
  the model's context like your instructions do. A malicious or careless server can steer the model
  through them.
- **The results are untrusted input**, as any tool result is, and they come from a
  system you don't control.
- **The server acts with its own permissions.** Connecting one gives the model whatever the server
  can do. Connect only servers you trust, and give them the narrowest credentials that work.

MCP connects an agent to *tools*. Connecting an agent to another *agent* is a separate protocol,
covered with the multi-agent patterns ([several agents](multi-agent.md)). How the frameworks use
MCP, and how to share tools between agents, is in [sharing tools](production/07-shared-tools.md).

## What this harness leaves out

The loop of [the agent loop](agent-harness.md), with these additions, is complete for one question in one
process. Everything below is missing, and each row is a chapter of this book. [What each framework provides](frameworks.md) has the full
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

The next chapter connects several agents: [multi-agent patterns](multi-agent.md). The two after
it step back from a single run: [where an agent sits in a system](deployment-patterns.md)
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
