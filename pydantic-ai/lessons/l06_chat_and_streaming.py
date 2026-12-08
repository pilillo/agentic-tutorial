"""Lesson 6 - Conversations and streaming.

Agents are stateless: to continue a conversation, pass the previous
messages back with `message_history`. `run_stream` yields text as it is
generated. Together they make a small terminal chat.
"""

import asyncio

from pydantic_ai import Agent

from lessons.common import get_model

agent = Agent(get_model(), instructions="You are a witty bookshop assistant. Keep answers short.")


async def main() -> None:
    history = []
    print("Chat with the bookshop (empty line to quit)")
    while prompt := input("\nyou> ").strip():
        async with agent.run_stream(prompt, message_history=history) as result:
            print("bot> ", end="", flush=True)
            async for delta in result.stream_text(delta=True):
                print(delta, end="", flush=True)
        print()
        history = result.all_messages()  # carry the conversation forward


if __name__ == "__main__":
    asyncio.run(main())
