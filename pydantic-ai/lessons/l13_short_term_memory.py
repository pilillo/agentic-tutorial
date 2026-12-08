"""Lesson 13 - Short-term memory: keeping the conversation within budget.

Passing the whole history back every turn (lesson 6) works until the
conversation outgrows the context window, and every turn re-pays for all
earlier tokens. A *history processor* rewrites the history before each
model request. Two classic strategies:

  * sliding window: keep the last N turns. Cheap, but forgets everything older.
  * rolling summary: once the history gets long, replace old turns with an
    LLM-written summary. Costs one extra call now and then, keeps the gist.

Things to know:
  * Cut only at the start of a turn (a request with a user prompt), so a
    tool call is never separated from its result; providers reject that.
  * Use `instructions=`, not `system_prompt=`: instructions are re-sent on
    every request, so trimming the history can't drop them.
  * The processed history is what ends up in `result.all_messages()`. If you
    need a complete audit log, store the raw messages yourself.
  * Built-in alternative: `capabilities=[CompactionThreshold(fraction=0.8),
    NativeCompaction()]` uses the provider's own compaction where supported.
"""

import asyncio

from pydantic_ai import Agent, ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.capabilities import ProcessHistory

from lessons.common import get_model, render_transcript

INSTRUCTIONS = "You are a bookshop assistant. Keep answers to two sentences."


def turn_starts(messages: list[ModelMessage]) -> list[int]:
    """Indexes of the requests that start a new user turn."""
    return [
        i
        for i, m in enumerate(messages)
        if isinstance(m, ModelRequest) and any(isinstance(p, UserPromptPart) for p in m.parts)
    ]


def sliding_window(keep_turns: int):
    def processor(messages: list[ModelMessage]) -> list[ModelMessage]:
        starts = turn_starts(messages)
        return messages if len(starts) <= keep_turns else messages[starts[-keep_turns]:]

    return processor


summarizer = Agent(
    get_model(),
    instructions=(
        "Summarise this conversation between a customer and a bookshop assistant in under 100 words. "
        "Keep names, preferences, budget, decisions and open questions. Write it as notes."
    ),
)


def rolling_summary(trigger_turns: int, keep_turns: int):
    async def processor(messages: list[ModelMessage]) -> list[ModelMessage]:
        starts = turn_starts(messages)
        if len(starts) <= trigger_turns:
            return messages
        old, recent = messages[: starts[-keep_turns]], messages[starts[-keep_turns]:]
        summary = (await summarizer.run(render_transcript(old))).output
        return [
            ModelRequest(parts=[UserPromptPart(f"[Notes from earlier in this conversation]\n{summary}")]),
            ModelResponse(parts=[TextPart("Thanks, I'll keep those notes in mind.")]),
            *recent,
        ]

    return processor


agents = {
    "full history": Agent(get_model(), instructions=INSTRUCTIONS),
    "window (2 turns)": Agent(get_model(), instructions=INSTRUCTIONS, capabilities=[ProcessHistory(sliding_window(2))]),
    "summary": Agent(get_model(), instructions=INSTRUCTIONS, capabilities=[ProcessHistory(rolling_summary(4, 2))]),
}

CONVERSATION = [
    "Hi, I'm Ada. I'm looking for a gift for my brother Tom.",
    "He loved Dune and The Expanse.",
    "He didn't like Foundation, too dry for him.",
    "My budget is about 30 euros.",
    "What do you think of Hyperion?",
    "Remind me: what's my name, who is the gift for, and what's my budget?",
]


async def main() -> None:
    for name, agent in agents.items():
        history: list[ModelMessage] = []
        tokens = []
        for prompt in CONVERSATION:
            result = await agent.run(prompt, message_history=history)
            history = result.all_messages()
            tokens.append(result.usage.input_tokens)
        print(f"\n=== {name}\ninput tokens per turn: {tokens}\nstored messages: {len(history)}")
        print(f"last answer: {result.output}")


if __name__ == "__main__":
    asyncio.run(main())
