---
title: "Lesson 6: Conversations and streaming"
description: "Carry a conversation with message_history and stream replies token by token."
order: 6
---

# Lesson 6: Conversations and streaming

**Goal:** build a small terminal chat that remembers the conversation and prints replies as they're generated.
**File:** [`lessons/l06_chat_and_streaming.py`](../lessons/l06_chat_and_streaming.py)

## The idea

Agents are stateless. A conversation is just the list of previous messages, passed back on
each run. Streaming changes only how you receive the answer, not what it is.

## The code

```python
        async with agent.run_stream(prompt, message_history=history) as result:
            print("bot> ", end="", flush=True)
            async for delta in result.stream_text(delta=True):
                print(delta, end="", flush=True)
        print()
        history = result.all_messages()  # carry the conversation forward
```

- `all_messages()` returns the whole history including this turn; `new_messages()` only this turn.
- To store a conversation (database, file), serialise it with `result.all_messages_json()` and
  load it with `ModelMessagesTypeAdapter.validate_json(...)`.
- The history grows forever here. [Lesson 13](13-short-term-memory.md) fixes that.

## Run it

Real run on `qwen2.5-coder:1.5b-instruct`:

```text
you> Hi, any tips for a long train ride?
bot> Sure! Try to bring some music or a good book to keep you entertained. Also, don't forget to stretch and eat healthy snacks.

you> Something shorter?
bot> Stretch and eat healthy snacks!
```

"Something shorter?" only makes sense with the history: the model understood it as "a shorter
answer".

## In the other frameworks

- **LangGraph** ([lesson 6](../../langgraph/docs/06-checkpointers.md), [lesson 13](../../langgraph/docs/13-streaming.md)): a conversation is a thread, kept by the checkpointer. Streaming shows node updates, custom progress events and the model's tokens.
- **Flink Agents** ([lesson 10](../../flink-agents/docs/10-datastream-and-windows.md)): there is no chat. Each event is a run; the stream is the data, not the reply.

## Try it

- Save `history` to a JSON file on exit and load it on start, so the chat survives restarts.

**Next:** [Lesson 7: Multiple agents](07-multi-agent.md)
