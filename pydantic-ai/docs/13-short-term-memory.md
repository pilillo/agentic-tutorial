---
title: "Lesson 13: Short-term memory"
description: "Keep long conversations within budget: sliding window vs rolling summary, with real token counts."
order: 13
---

# Lesson 13: Short-term memory

**Goal:** stop the conversation history from growing until it's too expensive, or too long for
the model, without forgetting what matters.
**File:** [`lessons/l13_short_term_memory.py`](../lessons/l13_short_term_memory.py)

## The idea

In lesson 6 every turn sends the entire history again. Cost grows with every turn, and eventually
the context window is full. A **history processor** rewrites the history before each model
request. Two classic strategies:

| Strategy | How | Cost | Forgets |
|---|---|---|---|
| Sliding window | keep the last N turns | cheapest | everything older than N turns |
| Rolling summary | once long, replace old turns with an LLM-written summary | one extra call now and then | details, but keeps the gist |

```mermaid
flowchart LR
    subgraph Window
        W1[turn 5] --- W2[turn 6]
    end
    subgraph Summary
        S0["notes: Ada, gift for Tom, 30 EUR"] --- S1[turn 5] --- S2[turn 6]
    end
```

## The code

Cut only where a turn starts. A turn starts at a request that contains a user prompt. Cutting
anywhere else could separate a tool call from its result, and providers reject that.

```python
def turn_starts(messages: list[ModelMessage]) -> list[int]:
    """Indexes of the requests that start a new user turn."""
    return [
        i
        for i, m in enumerate(messages)
        if isinstance(m, ModelRequest) and any(isinstance(p, UserPromptPart) for p in m.parts)
    ]
```

The rolling summary flattens the old turns to plain text (so the summariser never sees tool calls
it has no tools for), summarises them, and puts the notes first:

```python
        old, recent = messages[: starts[-keep_turns]], messages[starts[-keep_turns]:]
        summary = (await summarizer.run(render_transcript(old))).output
        return [
            ModelRequest(parts=[UserPromptPart(f"[Notes from earlier in this conversation]\n{summary}")]),
            ModelResponse(parts=[TextPart("Thanks, I'll keep those notes in mind.")]),
            *recent,
        ]
```

Attach a processor as a capability:

```python
    "window (2 turns)": Agent(get_model(), instructions=INSTRUCTIONS, capabilities=[ProcessHistory(sliding_window(2))]),
```

Two details worth knowing:

- Use `instructions=`, not `system_prompt=`. Instructions are sent fresh with every request, so
  trimming the history can't remove them.
- **The processed history is what you get back** from `result.all_messages()`. If you need a
  complete record (for audits or support), save the raw messages separately.

## Run it

The lesson runs the same 6-turn conversation through three agents. The last turn asks: "Remind
me: what's my name, who is the gift for, and what's my budget?"

Real run on `qwen2.5-coder:1.5b-instruct`:

```text
=== full history
input tokens per turn: [43, 94, 142, 188, 226, 277]
stored messages: 12
last answer: Your name is Ada, you're looking for a gift for Tom, and your budget is about 30 euros.

=== window (2 turns)
input tokens per turn: [43, 87, 120, 97, 95, 111]
stored messages: 4
last answer: I don't have access to your information. Can you provide me with some context about the gift you are looking for?

=== summary
input tokens per turn: [43, 77, 106, 145, 171, 220]
stored messages: 8
last answer: Your name is Ada, the gift is for Tom, and your budget is 30 euros.
```

The window stays flat but has forgotten the name and the budget. The summary remembers both, at
about 20% fewer tokens than the full history by turn 6. Over 50 turns the gap would be far larger.

## What can go wrong

- **The summary loses something important.** Tell the summariser what to keep (here: names,
  preferences, budget, decisions, open questions).
- **The summary costs tokens too.** The summary call is not in the counts above. Summarise rarely
  (when the history gets long), not every turn.
- **Facts that should outlive the conversation**, like "Ada only buys paperbacks", don't belong in
  short-term memory at all. That's [lesson 14](14-long-term-memory.md).

## Built-in alternative

PydanticAI 2.79 can also compact the history automatically with the provider's own compaction,
for models that support it: `capabilities=[CompactionThreshold(fraction=0.8), NativeCompaction()]`.
The hand-written processors above work with every provider, including local ones.

## In the other frameworks

- **LangGraph** ([lesson 6](../../langgraph/docs/06-checkpointers.md)): the checkpointer keeps a thread's state, messages included, across calls and restarts. Trimming it is still up to you.
- **Flink Agents** ([lesson 7](../../flink-agents/docs/07-memory.md)): sensory memory lives for one run; short-term memory is Flink keyed state, per key, checkpointed with the job.

## Try it

- Make a window that keeps the last N turns plus the *first* turn, which often holds the task.
- Trigger the summary on estimated tokens instead of turn count (`len(text) / 4` is a fair estimate).

**Next:** [Lesson 14: Long-term memory](14-long-term-memory.md)
