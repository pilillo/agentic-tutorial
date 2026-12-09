# 7. Sharing tools between agents

An organisation that runs agents ends up with both kinds: a chat assistant that answers "is
there a known issue with the payment service?" and a stream agent that asks the same question
for every unusual log window. Both need the same tools. Implementing them twice means two sets
of permissions, two audit logs, and two answers that drift apart.

**Back to:** [Running agents in production](../production-concerns.md)

---

## MCP: one implementation, many agents

The **Model Context Protocol** (MCP) puts tools (and prompts) behind a server that any agent
framework can call. Both projects in this repository can use it.

```mermaid
flowchart LR
    subgraph Agents
        C[chat assistant<br/>PydanticAI]
        S[log-triage agent<br/>Flink Agents]
    end
    C -->|MCP| R[incident tools server<br/>read: lookup_known_issue, recent_incidents]
    S -->|MCP| R
    C -->|MCP, with approval| W[incident actions server<br/>write: open_incident, close_incident]
    R & W --> DB[(incident system)]
```

**Flink Agents 0.4:** declare the server as a resource with the `@mcp_server` decorator: a
method returning `ResourceDescriptor(clazz=ResourceName.MCP_SERVER, endpoint=...)`. Its tools
(and prompts) are then registered by name, and the chat model setup lists them in `tools=[...]`
like local tools. The log-triage example calls its lookup as a local tool, so it has no MCP
server. A runnable MCP example ships inside the Flink Agents package:
`flink_agents/e2e_tests/e2e_tests_integration/e2e_tests_mcp/` in the installed package
(`flink-agents/python/.venv/lib/python3.11/site-packages/`), with an MCP server to start first
and an agent that uses its `add` tool and `ask_sum` prompt.

The MCP server resource also accepts `headers` (for authentication), `timeout` (seconds, default
30) and `sse_read_timeout` (default 5 minutes).

**PydanticAI 2.79:** MCP servers are used as toolsets (`toolsets=[...]` on the agent), through
the `MCPToolset` client. It needs the `pydantic-ai-slim[mcp]` extra, which this repository
doesn't install.

---

## Split read and write tools by server

The safest place to enforce "the stream agent can't change anything" is the server, not the
client.

- Put read tools and write tools on **different servers** (or endpoints with different
  credentials). The stream agent gets credentials only for the read server.
- A client-side filter ("only list these tools") is useful too, but a configuration mistake
  there exposes the write tools. A missing credential can't.
- Write tools take an **idempotency key** argument, so a retried or replayed call creates nothing
  twice ([page 3](03-failures-and-backpressure.md#side-effects-and-recovery)).

---

## The two kinds of agent load a tool very differently

| | Chat assistant | Stream agent |
|---|---|---|
| Calls | when a person asks: a few per minute | per unusual event or window: possibly hundreds per second |
| Pattern | bursty, follows office hours | constant, with spikes during incidents, **exactly when the backend is under stress** |
| Latency budget | a few seconds, a person is waiting | adds to every run; slows the whole stream ([page 3](03-failures-and-backpressure.md#backpressure-when-the-model-cant-keep-up)) |
| On failure | the user asks again | the model gets ``Tool `name` execute failed.`` and decides without the information |

Consequences for the stream side:

- **Its own rate limit and credentials,** so it can't starve the chat assistant, and so the server
  can tell who is calling.
- **A cache** in the server for repeated questions ("known issues for `api-1`" doesn't change
  every second).
- **Short timeouts.** The Flink Agents MCP client defaults to a 30-second timeout and a 5-minute
  read timeout for streamed responses. That's far too long for a call made on every run.
- **Decide what a failed lookup means.** If `lookup_known_issue` raises, the model only learns
  that it failed, and might conclude anything. Your result action never sees the tool call: it
  gets the final answer. So make the failure visible in the answer: the tool catches its own
  errors and returns an explicit `{"status": "unavailable"}`, the output schema has a field such
  as `known_issue_checked: bool`, and a rule in code applies the safe default when it's false
  (for triage, `alert`: [page 2](02-untrusted-input.md#4-let-the-model-escalate-never-suppress)).
- **Or don't call it at all.** If every run needs the same lookup, do it in the stream before
  the agent (a join with the incident data, kept up to date by Flink) and put the result in the
  prompt. That's pattern F in [Agent architectures](../architecture.md#6-typical-patterns), the
  other way around: the stream provides the context, so the agent doesn't need a tool call.

The example's lookup follows that contract: it never raises, and every outcome is an explicit
status that the model copies into `known_issue_status`:

<!-- excerpt: ../../flink-agents/python/src/log_triage/backends.py#lookup_known_issue -->
```python
def lookup_known_issue(source: str, description: str) -> str:
    """Look up known issues for a log source.

    Parameters
    ----------
    source : str
        The log record's source, e.g. payments-api.
    description : str
        A short description of the problem in the record.
    """
    # Never raises: a tool that raises only tells the model "execute failed".
    # An explicit status lets the agent's rules handle the failure (page 7).
    try:
        issues = json.loads(KNOWN_ISSUES_FILE.read_text())
    except (OSError, ValueError) as error:
        return json.dumps({"status": "unavailable", "error": str(error)[:200]})
    text = description.lower()
    for issue in issues:
        if source in issue["sources"] and any(k in text for k in issue["keywords"]):
            return json.dumps({"status": "found", "id": issue["id"], "summary": issue["summary"]})
    return json.dumps({"status": "not_found"})
```

---

## Tool results are untrusted input too

A shared tool returns text written by other people: incident descriptions, ticket comments,
documentation. It reaches the model through a channel the agent trusts.

- Apply the same rules as for event content ([page 2](02-untrusted-input.md)): delimited, treated
  as data, outputs constrained.
- Prefer tools that return **structured fields** (ids, statuses, timestamps) over free text.

**MCP prompts change your agent without a deploy.** Flink Agents can use prompts served by the
MCP server. Convenient, but whoever controls the server now controls your agent's instructions,
and a change there changes behaviour with no release on your side. Version them, and record the
version with each output ([page 1](01-change-and-replay.md#stamp-every-output)).

---

## Agents calling agents

Sometimes the shared thing is not a tool but another team's **agent**: a "billing expert" that
other agents consult. Agent-to-agent protocols such as A2A expose an agent as a service, with
its own model, memory and permissions.

- For a chat assistant, this is delegation across a network
  ([lesson 7](../../pydantic-ai-tutorial/docs/07-multi-agent.md) does it in-process).
- For a stream agent, calling another agent per event multiplies cost and latency. Prefer to
  call it asynchronously, from a queue of selected cases, outside the per-event path
  ([pattern E](../architecture.md#6-typical-patterns)).
- Check your framework's current support before relying on a protocol: it changes quickly.

---

## Checklist

- [ ] Shared tools behind MCP servers, not reimplemented per agent
- [ ] Read and write tools on separate servers or credentials; stream agents get read only
- [ ] Write tools take an idempotency key
- [ ] A separate rate limit, cache and short timeouts for stream callers
- [ ] An explicit default when a tool call fails
- [ ] Lookups that every run needs moved into the stream, before the agent
- [ ] Tool results and MCP prompts treated as untrusted and versioned
