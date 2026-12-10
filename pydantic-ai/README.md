# PydanticAI walkthrough

A hands-on tour of [PydanticAI](https://ai.pydantic.dev) built around one example, a
**bookshop assistant**. Lessons 1–8 cover the foundations. Lessons 9–16 cover
what production agents need: extraction, routing, guardrails, tool permissions,
short- and long-term memory, retrieval and evals. Lesson 17 leaves the bookshop: it's the
on-call assistant at the end of this repository's [pipeline](../docs/pipeline.md), after
[Flink Agents](../flink-agents/README.md) and [LangGraph](../langgraph/README.md). Lessons 18
and 19 trace and evaluate it. Each lesson is
a single runnable file.

**📖 Start here: [5-minute quick start](docs/00-quickstart.md)**, then follow the
[step-by-step guides](docs/index.md) (one page per lesson: concept, code walkthrough, real
output, what goes wrong, exercises). The [cheat sheet](docs/cheatsheet.md) has the API on one page, and
[deploying PydanticAI agents](docs/architecture-patterns.md) covers how to run them in a system.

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
export MODEL=ollama:qwen3:1.7b          # or any model you have pulled
export THINKING=off                     # optional: much faster, worse at multi-step tool use
uv run python -m lessons.l09_extraction
```

How well small local models handle tools and structured answers depends on the model, and on
whether a run needs both:

- **Calling tools:** `qwen2.5-coder:1.5b` writes the call as text instead of making it;
  `qwen3:1.7b` makes real tool calls.
- **A structured answer alone** (no tools in the run) is reliable even at 1.5B with Ollama's
  constrained JSON generation, `NativeOutput`. Lessons that only need a structured answer use it
  automatically on Ollama (`structured()` in [lessons/common.py](lessons/common.py)).
- **Tools and a structured answer in the same run** is the hard case. Constrained JSON forbids
  tool calls ([lesson 17](docs/17-oncall.md)). Asking for the answer as a tool call (PydanticAI's
  default) failed on `qwen3:1.7b` for 11 of 24 questions in
  [lesson 19](../docs/evaluation/02-error-analysis.md). What worked best there was letting the
  model answer in plain text and deriving the structure in code.
Lessons 14–15 embed text with your local `nomic-embed-text` (override with `EMBED_MODEL`).

| Lessons | Needs tool calling? | qwen2.5-coder:1.5b | qwen3:1.7b / API model |
|---|---|---|---|
| 1, 2, 5, 6, 9, 10, 11, 13, 14, 15, 16 | no | runs; quality varies (see lesson 16) | ✓ |
| 3, 4, 7, 12 | yes | ✗ writes the tool call as text | ✓ (see [lesson 3](docs/03-tools.md#what-can-go-wrong) for measurements) |
| 17, 18, 19 | yes, and a structured answer | ✗ | runs, unreliably: measured in [lesson 19](../docs/evaluation/02-error-analysis.md) |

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

### Putting it together

| # | File | Concept | Key API |
|---|------|---------|---------|
| 17 | [l17_oncall.py](lessons/l17_oncall.py) | The on-call assistant: the last stage of the [pipeline](../docs/pipeline.md), answering from the incidents Flink Agents opened and LangGraph resolved, with every cited id checked | tools + dynamic instructions, output validator, `message_history` |
| 18 | [l18_traces.py](lessons/l18_traces.py) | [Observing an agent](../docs/evaluation/01-observability.md): OpenTelemetry spans to a file, read back as runs with tool calls, retries, tokens and cost | `Agent.instrument_all`, `InstrumentationSettings`, `genai-prices` |
| 19 | [l19_error_analysis.py](lessons/l19_error_analysis.py) | [From failures to pass rates](../docs/evaluation/02-error-analysis.md): dataset, error analysis, failure taxonomy, PASS/FAIL criteria, a judge checked against human labels | `pydantic_evals` `Dataset`, `LLMJudge` |

[tests/test_advanced.py](tests/test_advanced.py) proves the safeguards hold even when the
scripted "LLM" misbehaves: invented titles, made-up citations, a failing judge, prompt leaks,
skipped approvals, orphaned tool calls and memory poisoning.

#### Results from runs on `qwen2.5-coder:1.5b` (CPU only)

- **Extraction**: got the customer details, the gift flag and the questions, but the books and
  dates varied between runs: one run extracted no books, and "next Friday" was never resolved correctly.
- **Routing**: 5 of 8 eval cases right; escalations (legal threats, abuse) were missed, also by qwen3:1.7b.
- **Guardrail judge**: 3 of 6 on qwen2.5-coder (missed every reworded attack); 6 of 6 on qwen3:1.7b with thinking, but up to 80 s per message on CPU.
- **Short-term memory**: after 6 turns, the sliding window forgot the user's name; the rolling summary remembered it with ~20% fewer tokens.
- **RAG**: answers varied between runs even when retrieval found the right section. The lesson prints the retrieved sections so you can tell retrieval failures from generation failures.

The [guides](docs/index.md) show the full output of each run and explain every failure.

### Testing

All lessons have offline tests that run in about two seconds without any model:

```bash
uv run pytest -v
```

## Where to go next

- **MCP servers** as toolsets (`toolsets=[...]`) to plug in external tools.
- **Observability** with Logfire / OpenTelemetry (`logfire.instrument_pydantic_ai()`).
- **Graphs** (`pydantic_graph`) for explicit multi-step workflows.
- **Durable execution** (`pydantic_ai.durable_exec`) for long-running agents that survive restarts.
- **Built-in compaction**: `CompactionThreshold` + `NativeCompaction` capabilities.
