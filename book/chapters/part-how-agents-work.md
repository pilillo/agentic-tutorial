Every agent framework is built on the same small loop: send the conversation to a model, run the
tools it asks for, check its answer, repeat. The first chapter takes that loop apart, one step at
a time, with a real model: what is sent, what comes back, and what the harness does with it. The
second is about long runs: the scratchpad, the context window, and how the harness keeps what the
model sees within it. The third asks whether a task needs an agent at all, or a rule, one model
call or a fixed workflow. The fourth adds what an agent that acts needs: a person who approves, a
sandbox for code the model writes, and tools from other services through MCP. The fifth connects
several agents: the multi-agent patterns, built on the same
loop, and what goes wrong between agents.

The next two chapters zoom out from one run to a system:

- **Where an agent sits in a system:** how an agent is called (chat, a function inside an app, a
  queue of jobs, a stream of events, a long workflow with people in it), and how it scales.
- **Stateless and stateful agents:** where the state of a run lives. This is the question that
  puts PydanticAI and LangGraph on one side and Flink Agents on the other.

These chapters mention the frameworks before you've met them. Read them for the ideas, and come
back once you have worked through a few lessons.
