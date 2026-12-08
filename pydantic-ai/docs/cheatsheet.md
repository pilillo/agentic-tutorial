---
title: "PydanticAI cheat sheet"
description: "The PydanticAI API used in this series, on one page."
order: 0.6
---

# PydanticAI cheat sheet

Everything below is used somewhere in the lessons; the number in brackets is the lesson.

## Agents and runs

```python
agent = Agent("anthropic:claude-sonnet-5-5", instructions="...", output_type=str, deps_type=MyDeps, retries=1)

result = agent.run_sync("prompt", deps=deps)          # sync                          [1]
result = await agent.run("prompt", deps=deps)         # async                         [7]
async with agent.run_stream("prompt") as stream:      # streaming                     [6]
    async for delta in stream.stream_text(delta=True): ...

result.output          # the answer: str or your output type
result.usage           # tokens and requests (a property, not a method)
result.all_messages()  # full history; pass it back as message_history=           [6]
```

## Output

| You want | `output_type=` | Lesson |
|---|---|---|
| Text | `str` (default) | 1 |
| A typed object | `MyModel` | 2 |
| One of several types (routing) | `[OrderIntent, RefundIntent]` | 10 |
| Text, or pause for approval | `[str, DeferredToolRequests]` | 12 |
| Structured output on small local models | `NativeOutput(MyModel)` | 9 |

## Tools

```python
@agent.tool_plain                                  # no context needed                [3]
def check_stock(book_id: str) -> dict: """Docstring = tool description."""

@agent.tool                                        # gets RunContext: ctx.deps, ctx.usage [4]
def get_price(ctx: RunContext[Deps], book_id: str) -> str: ...

@agent.tool(prepare=staff_only)                    # hide the tool per run          [12]
raise ModelRetry("explain what to fix")            # model tries again              [5]
raise ApprovalRequired(metadata={...})             # pause for a human              [12]
```

## Instructions and validation

```python
@agent.instructions                                # computed on every run          [4]
def personalise(ctx: RunContext[Deps]) -> str: ...

@agent.output_validator                            # business rules on the output   [5]
def check(ctx: RunContext[Deps], out: Order) -> Order: ...
```

## Capabilities (hooks around the run)

```python
hooks = Hooks()                                    # from pydantic_ai.capabilities
@hooks.on.before_run            # inspect ctx.prompt, raise to block             [11]
@hooks.on.after_output_process  # rewrite or reject the final output              [11]
@hooks.on.before_tool_execute   # policy, audit; raise SkipToolExecution(msg)     [12]
agent = Agent(..., capabilities=[hooks, ProcessHistory(trim_function)])          # [13]
```

## Limits and errors

| Thing | Use |
|---|---|
| `UsageLimits(request_limit=10)` | cap a run, sub-agents included with `usage=ctx.usage` [7] |
| `UnexpectedModelBehavior` | raised when the model still fails after `retries` [5] |
| `ToolDenied("why")` | reject an approval; the model sees the reason [12] |

## Testing

```python
models.ALLOW_MODEL_REQUESTS = False                # block accidental real calls     [8]
with agent.override(model=TestModel()): ...        # fake but schema-valid output    [8]
with agent.override(model=FunctionModel(fn)): ...  # script the model step by step   [8]
```

## Embeddings and evals

```python
Embedder("ollama:nomic-embed-text").embed_query_sync("text").embeddings[0]          # [15]
Dataset(cases=[Case(inputs=..., expected_output=...)], evaluators=[EqualsExpected()])  # [16]
```
