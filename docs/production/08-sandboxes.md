# 8. Sandboxes for agents

A tool that runs code the model wrote gives the model your process's permissions: your files,
your environment variables and credentials, your network, your CPU and memory. The same is true
of a coding agent that runs shell commands. Approval ([controlling what an agent may do](../agent-control.md#asking-a-person-first))
helps when a person can judge each action, but nobody can read every generated script. The
code has to run somewhere where the worst it can do is acceptable: a **sandbox**.

**Back to:** [Running agents in production](../production-concerns.md)

---

## What a sandbox has to take away

| Resource | Default for agent code | Why |
|---|---|---|
| Network | none; or only an allow-list, through a proxy | the main way data leaves: a prompt injection that reads a secret also needs to send it somewhere |
| Filesystem | read-only, plus a small scratch area; never the host's home or repo, unless that is the job | stops it reading keys and changing your code |
| Credentials | none in the environment; short-lived, narrowly scoped tokens when a tool needs one | anything the code can read, the model can be talked into printing |
| CPU, memory, processes | hard limits | a loop or a fork bomb should fail alone, not take the host with it |
| Time | a wall-clock limit, enforced from outside | the code can't be trusted to stop itself |
| Privileges | an unprivileged user, no capabilities, no privilege escalation | narrows what an escape can reach |
| Lifetime | a fresh sandbox per run, or per session, then thrown away | nothing one run leaves behind affects the next |

[`foundations/sandbox.py`](../../foundations/sandbox.py) does all of this with `docker run`
flags, and shows ten hostile snippets failing. That is a good start on a laptop. It leaves the
question this page is about: how strong the wall between the code and the host is.

## The options, from weakest to strongest isolation

| Option | What isolates the code | Start-up | Good for | Watch out for |
|---|---|---|---|---|
| A subprocess with OS limits | resource limits, a separate user | milliseconds | code you mostly trust | it sees the same filesystem and network unless you take them away |
| OS sandbox: [Seatbelt](https://developer.apple.com/documentation/security/app-sandbox) (macOS), [bubblewrap](https://github.com/containers/bubblewrap), Landlock and seccomp (Linux) | kernel policy on files, network and system calls | milliseconds | coding agents on a developer's own machine | policies are hard to get right; escapes and leaks through allowed paths are reported regularly |
| A hardened container (Docker, Podman) | namespaces, cgroups, seccomp | about a second | a laptop, CI, a trusted team | **shares the host kernel**: one kernel bug is an escape |
| [gVisor](https://gvisor.dev) | a user-space kernel between the container and the host | about a second | containers running untrusted code; drop-in for Docker (`--runtime=runsc`) | some system calls are slower or unsupported |
| MicroVM: [Firecracker](https://firecracker-microvm.github.io), [Kata Containers](https://katacontainers.io) | a separate kernel, in a lightweight virtual machine | Firecracker states under 125 ms | untrusted code from many users | needs virtualisation on the host; more to run yourself |
| [WebAssembly](https://webassembly.org) ([Wasmtime](https://wasmtime.dev), [Pyodide](https://pyodide.org)) | the Wasm runtime: no system calls except those you grant | milliseconds | small computations, in-process | not every library works; Python runs much slower |

## Hosted sandboxes

If you don't want to run the isolation yourself, several services create a sandbox per call
through an API. Most run each sandbox in a microVM or under gVisor; check each provider's own
documentation for what it uses today, and for where your data goes.

| Service | What you get |
|---|---|
| [E2B](https://e2b.dev) | Firecracker sandboxes for agents, with Python and JavaScript SDKs and a code-interpreter template |
| [Modal Sandboxes](https://modal.com/docs/guide/sandbox) | containers under gVisor, created from code, with GPU access |
| [Daytona](https://www.daytona.io) | sandboxes for running agent-generated code, with SDKs |
| [Cloudflare Sandbox SDK](https://developers.cloudflare.com/sandbox/) | containers started from a Worker |
| [Vercel Sandbox](https://vercel.com/docs/vercel-sandbox) | Firecracker microVMs for running untrusted code |

Model providers also offer code execution as a server-side tool: the model's provider runs the
code in its own sandbox, and you never host it. That is the least work, but the code can only
reach what the provider's sandbox can, and the data is processed by the provider.

## How coding agents do it

Coding agents run commands on a developer's machine, where a container per command would be too
slow and would hide the files the agent is meant to change. They use the OS sandbox instead:

- **Claude Code** can run commands in a sandbox that limits writes to the working folder and
  sends network traffic through a proxy that allows only approved domains. It uses Seatbelt on
  macOS and bubblewrap on Linux. The runtime is open source as
  [`sandbox-runtime`](https://github.com/anthropic-experimental/sandbox-runtime), and can wrap
  other programs too ([Claude Code sandboxing](https://docs.anthropic.com/en/docs/claude-code/sandboxing)).
- **OpenAI's Codex CLI** also uses Seatbelt on macOS, with sandbox modes that range from
  read-only to writing in the workspace ([the Codex repository](https://github.com/openai/codex)).

The pattern is the same in both: **the filesystem rule gives the agent its folder, and the
network rule decides what can leave.** Inside those two rules, the agent can run commands
without asking for each one. Outside them, it asks a person.

## Where the sandbox sits in an agent

None of the three frameworks in this book runs code in a sandbox for you. A sandbox is behind a
tool, like any other backend:

```text
model -> tool call run_python(code) -> your tool function -> sandbox API or docker run -> output text -> model
```

So the same tool works in all three: a PydanticAI tool function, a LangGraph tool node, or a
Flink Agents `@tool`. Decide three things for that tool:

1. **What it returns.** Only the output text, cut to a length, never the sandbox's credentials
   or the host's paths. A long output is also a prompt: whatever the code prints, the model
   reads.
2. **How long a sandbox lives.** Per call is the safest. Per conversation lets the model build
   on files it wrote, and is what code interpreters do. Never shared between users.
3. **What happens on failure.** A timeout or a crash is a result for the model ("stopped: still
   running after 10s"), not an exception that ends the run, as with any other tool in
   [the agent loop](../agent-harness.md#what-a-tool-result-does-to-the-loop).

A Flink Agents job adds one constraint: the tool runs inside a stream operator, so a sandbox
that takes a second to start limits throughput. Use a pool of warm sandboxes, or a hosted
service with fast start-up, and set a timeout below the action's own
([Slow models, timeouts and poison events](03-failures-and-backpressure.md)).

## Checklist

- [ ] Model-written code never runs in the agent's own process.
- [ ] The sandbox has no network, or an allow-list through a proxy.
- [ ] No credentials in the sandbox's environment or files.
- [ ] Memory, CPU, process and wall-clock limits, enforced from outside.
- [ ] A fresh sandbox per call or per session; nothing shared between users.
- [ ] For code from people you don't know, isolation stronger than a container: gVisor, a
      microVM, or a hosted sandbox.
- [ ] Hostile snippets in the tests, as in `foundations/test_escalation.py`, so a changed flag
      can't quietly open the sandbox again.
