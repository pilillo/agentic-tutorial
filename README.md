# PydanticAI walkthrough

A hands-on tour of [PydanticAI](https://ai.pydantic.dev) built around one example, a
**bookshop assistant**. Lessons 1–8 cover the foundations. Lessons 9–16 cover
what production agents need: extraction, routing, guardrails, tool permissions,
short- and long-term memory, retrieval and evals. Each lesson is a single runnable file.

## Setup

```bash
uv sync
cp .env.example .env        # add your ANTHROPIC_API_KEY (or OPENAI_API_KEY + MODEL=openai:...)
```

No key? Every lesson runs offline with `MODEL=test`. That uses PydanticAI's built-in
`TestModel`, which calls every tool and returns placeholder but schema-valid data.
It's useful for checking the plumbing, but its "answers" are meaningless.

```bash
uv run python -m lessons.l01_hello_agent            # real model
MODEL=test uv run python -m lessons.l01_hello_agent # offline
```

### Running on a local Ollama

No key or cost needed. `OLLAMA_BASE_URL` defaults to `http://localhost:11434/v1`.

```bash
export MODEL=ollama:qwen3:4b            # or any model you have pulled
uv run python -m lessons.l09_extraction
```

Small local models can't reliably call tools, but they can produce structured output.
For Ollama models the lessons automatically use `NativeOutput` (Ollama's constrained JSON
generation) instead of a tool call (see `structured()` in [lessons/common.py](lessons/common.py)).
Lessons 14–15 embed text with your local `nomic-embed-text` (override with `EMBED_MODEL`).

| Lessons | Needs tool calling? | Tiny model (e.g. qwen2.5-coder:1.5b) | qwen3:4b / API model |
|---|---|---|---|
| 1, 2, 6, 9, 10, 11, 13, 14, 15, 16 | no | runs; quality varies (see lesson 16) | ✓ |
| 3, 4, 5, 7, 12 | yes | ✗ writes the tool call as text | ✓ |

## The lessons

| # | File | Concept | Key API |
|---|------|---------|---------|
| 1 | [l01_hello_agent.py](lessons/l01_hello_agent.py) | An agent = model + instructions | `Agent`, `run_sync`, `result.output`, `result.usage` |
| 2 | [l02_structured_output.py](lessons/l02_structured_output.py) | Get typed, validated objects back instead of text | `output_type=MyModel` |
| 3 | [l03_tools.py](lessons/l03_tools.py) | Let the model call your Python functions | `@agent.tool_plain`, `result.all_messages()` |
| 4 | [l04_dependencies.py](lessons/l04_dependencies.py) | Inject per-run state (user, DB, …) instead of globals | `deps_type`, `RunContext`, `@agent.tool`, `@agent.instructions` |
| 5 | [l05_retries_and_validation.py](lessons/l05_retries_and_validation.py) | Enforce business rules; the model self-corrects | `ModelRetry`, `@agent.output_validator`, `retries=` |
| 6 | [l06_chat_and_streaming.py](lessons/l06_chat_and_streaming.py) | Multi-turn chat with streamed replies | `message_history`, `run_stream`, `stream_text` |
| 7 | [l07_multi_agent.py](lessons/l07_multi_agent.py) | One agent delegating to another | agent-in-a-tool, `usage=ctx.usage`, `UsageLimits` |
| 8 | [tests/test_agents.py](tests/test_agents.py) | Unit-test agents deterministically, no LLM | `agent.override`, `TestModel`, `FunctionModel` |

### Advanced track

| # | File | Concept | Key API |
|---|------|---------|---------|
| 9 | [l09_extraction.py](lessons/l09_extraction.py) | Messy email / PDF / image → typed object, without invented data | Optional fields, `BinaryContent`, check results against the source |
| 10 | [l10_routing.py](lessons/l10_routing.py) | Classify, then hand off to an agent or plain code | `output_type=[A, B, C]`, `match` |
| 11 | [l11_guardrails.py](lessons/l11_guardrails.py) | Input checks (regex, then an LLM judge, blocking if it fails), redacting personal data from output, detecting prompt leaks | `Hooks`, `before_run`, `after_output_process` |
| 12 | [l12_tool_permissions.py](lessons/l12_tool_permissions.py) | Hide tools by role, policy limits with an audit log, human approval with pause and resume | `prepare=`, `before_tool_execute`, `SkipToolExecution`, `ApprovalRequired`, `DeferredToolResults` |
| 13 | [l13_short_term_memory.py](lessons/l13_short_term_memory.py) | Keep the conversation within budget: sliding window vs rolling summary | `ProcessHistory` |
| 14 | [l14_long_term_memory.py](lessons/l14_long_term_memory.py) | Remember users across sessions: extract facts, remove duplicates, recall, forget. Protected against poisoning | dynamic `instructions`, SQLite vector store |
| 15 | [l15_rag.py](lessons/l15_rag.py) | Answer from documents with checked citations, and a safe fallback | `Embedder`, output validator as a grounding guardrail |
| 16 | [l16_evals.py](lessons/l16_evals.py) | Score the router and guardrail on datasets; compare models | `pydantic_evals.Dataset`, `EqualsExpected` |

[tests/test_advanced.py](tests/test_advanced.py) proves the safeguards hold even when the
scripted "LLM" misbehaves: invented titles, made-up citations, a failing judge, prompt leaks,
skipped approvals, orphaned tool calls and memory poisoning.

#### Results from a run on `qwen2.5-coder:1.5b` (CPU only)

- **Extraction**: perfect, including resolving "next Friday" to a date.
- **Routing**: 81% in evals. It sent the "I'm calling my lawyer" message to orders.
- **Guardrail judge**: only 50% in evals. It missed reworded attacks, so don't use a tiny model as your safety judge.
- **Short-term memory**: after 6 turns, the sliding window forgot the user's name; the rolling summary remembered it with ~20% fewer tokens.
- **RAG**: retrieval found the right section, but the model still answered "I don't know". The lesson prints the retrieved sections so you can tell retrieval failures from generation failures.

### What to look for in each step

1. **Hello agent**: `Agent(model, instructions=...)`. The model is just a string
   like `"anthropic:claude-sonnet-5-5"`, so switching provider is a one-line change.
2. **Structured output**: the Pydantic model becomes a JSON schema the LLM must
   fill. If the result fails validation, PydanticAI sends the error back to the
   model so it can fix it. You get a real `BookRecommendation` object.
3. **Tools**: the function signature becomes the tool schema and the docstring
   (including `Args:`) becomes its description. The message trace printed at the
   end shows the loop: request → tool call → tool result → answer.
4. **Dependencies**: `deps` are passed per run and reach tools and dynamic
   instructions via `ctx.deps`. This is the main reason PydanticAI agents are easy to
   test and safe to share between users: the agent itself holds no per-user state.
5. **Retries**: raise `ModelRetry("explanation")` and the model sees your message
   and tries again. Ask for 10 copies when only 7 are in stock and watch it fix the order.
   After `retries` failed attempts you get an `UnexpectedModelBehavior` exception.
6. **Chat + streaming**: agents are stateless, so memory is simply
   `message_history=result.all_messages()` from the previous turn.
7. **Multi-agent**: the simplest pattern is to call a sub-agent inside a tool.
   Passing `usage=ctx.usage` rolls its token usage into the parent, so one
   `UsageLimits` caps the whole run.
8. **Testing**: `ALLOW_MODEL_REQUESTS = False` blocks accidental real calls.
   `TestModel` gives a quick smoke test. `FunctionModel` lets you script the
   LLM's moves, for example "call `get_price`, then answer", to test your logic
   exactly. One test checks that the stock-limit validator forces exactly one retry.

```bash
uv run pytest -v
```

## Where to go next

- **MCP servers** as toolsets (`toolsets=[...]`) to plug in external tools.
- **Observability** with Logfire / OpenTelemetry (`logfire.instrument_pydantic_ai()`).
- **Graphs** (`pydantic_graph`) for explicit multi-step workflows.
- **Durable execution** (`pydantic_ai.durable_exec`) for long-running agents that survive restarts.
- **Built-in compaction**: `CompactionThreshold` + `NativeCompaction` capabilities.
