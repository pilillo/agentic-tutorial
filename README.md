# PydanticAI walkthrough

A hands-on tour of [PydanticAI](https://ai.pydantic.dev) in 8 small lessons.
Each lesson adds one idea to the same example, a **bookshop assistant**, and
is a single runnable file of 30–60 lines.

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
- **Evals** with `pydantic_evals` to score agents on a dataset.
- **Graphs** (`pydantic_graph`) for explicit multi-step workflows.
