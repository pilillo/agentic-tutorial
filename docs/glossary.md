# Terms, and what each framework calls them

The concepts of a single agent (step, action, observation, scratchpad, budget) are defined in
[the parts of a ReAct agent](agent-harness.md#the-parts-of-a-react-agent) and at the start of
[Context](agent-context.md); the ones defined later in those chapters are also below. This
glossary also covers
the words the three frameworks use differently, or that mean something specific in this book.

## The same word, three meanings

| Term | In general | PydanticAI | LangGraph | Flink Agents |
|---|---|---|---|---|
| **Run** | one execution of an agent on one input | one `agent.run(...)` call: the loop until an answer | one invocation of the graph on a thread, until it ends or pauses | the processing of one input event, from the event to the outputs it causes |
| **State** | data a run reads and writes | none kept by the agent; the run's messages and your `deps` | the graph's state: a typed dict that nodes read and update | Flink keyed state: values kept per key, checkpointed with the job |
| **Memory** | what an agent knows beyond the current input | the message history you store and pass back, plus any store you add | thread state (via the checkpointer) and the cross-thread `Store` | sensory (one run), short-term (per key, in Flink state) and long-term (per job and key, in an external vector store via Mem0) memory |
| **Thread** | a conversation or case that continues over several runs | not a concept: you reload the history | a `thread_id`: the unit whose state the checkpointer saves | not a concept: the key plays this role |
| **Key** | what work is partitioned by | not a concept | not a concept (the thread is the unit) | the record's key (a service, a user): runs for one key never overlap, and state is per key |
| **Checkpoint** | saved state from which work can resume | none built in; durable execution engines record steps | the state saved after every step of a thread | a consistent snapshot of the whole job's state and input positions |
| **Session** | the span of one user's interaction | the history you keep between `run` calls | a thread | not a concept |
| **Tool** | a function the model can ask the harness to run | a function registered with `@agent.tool`, or a toolset | a LangChain tool, run by a `ToolNode` | a `@tool` resource, run by the built-in tool action |
| **Agent** | a model in a loop, with instructions and tools | an `Agent` object: model, instructions, tools, output type | a graph, or the prebuilt `create_agent` | an `Agent` class or `agent.yaml`: actions and resources; `ReActAgent` is the prebuilt loop |
| **Step** | one unit of work in a run | one model request and the tool calls it asks for | one node; a superstep runs all the nodes that are ready | one action handling one event |

## Other terms

| Term | Meaning |
|---|---|
| **Action** (Flink Agents) | a function triggered by events of given types or conditions, which can send new events |
| **Approval, interrupt** | pausing a run until a person decides. LangGraph's `interrupt()` saves the paused state; PydanticAI returns the pending calls as deferred tool requests |
| **Backpressure** | a slow stage making the stages before it slow down, instead of losing data (Flink, Kafka) |
| **Budget** | the limits that stop a run: a maximum number of steps, and in practice tokens, time and money |
| **Compaction** | replacing old parts of a context with a shorter summary, to fit the context window |
| **Context management** | choosing which part of the scratchpad the model sees when it doesn't all fit: a sliding window, compaction, or both |
| **Context poisoning** | a wrong or injected statement in the scratchpad that later steps treat as fact |
| **Context window** | how much text, in tokens, a model can read in one call |
| **Dead-letter queue** | where inputs that keep failing are moved, so the rest keeps flowing |
| **Deps** (PydanticAI) | per-run values passed to tools and instructions, such as the user or a database client |
| **Durable execution** | recording each step's result, so a crashed run resumes, automatically, without repeating finished steps (Temporal, DBOS). LangGraph's checkpointer and Flink's action state store give the "without repeating" part; with the checkpointer, something else must restart the run. See [checkpoints are not crash recovery](architecture.md#pydanticai-and-langgraph-same-scaling-model-different-defaults) |
| **Event** (Flink Agents) | a typed message between actions; the input and output events connect the agent to the stream |
| **Guardrail** | a check before or after the model, in code, that it can't talk its way around |
| **Handoff** | passing a task from one agent to another, which takes over |
| **Idempotency key** | an identifier that makes an action safe to repeat: the second attempt with the same key does nothing |
| **JobManager** (Flink) | the process that coordinates a job: schedules its subtasks, triggers checkpoints, restarts after failures |
| **Key group** (Flink) | a bucket of keys (by hash); state is stored, restored and moved between subtasks by key group |
| **LLM judge** | a model that grades another model's answers against criteria; trusted only after it agrees with people on labelled cases |
| **Lost in the middle** | models read the start and the end of a long context better than its middle (Liu et al., 2023) |
| **MCP** | Model Context Protocol: tools (and prompts) served to any agent over a standard protocol |
| **Node** (LangGraph) | a function in a graph, which reads the state and returns an update |
| **Query** | the user's request that starts a run |
| **Reducer** (LangGraph) | the rule that combines two updates to one state key, such as appending to a list |
| **Resource** (Flink Agents) | a named model connection, prompt, tool or store that actions use by name |
| **Savepoint** (Flink) | a checkpoint taken on purpose, in a portable format, to upgrade, rescale or move a job |
| **Scratchpad** | the run so far: instructions, query, then each step's thought, action and observation; a string, or a list of turns |
| **Store** (LangGraph) | memory shared across threads, searched by namespace and key |
| **Structured output** | an answer in a schema the harness validates; a failed validation goes back to the model |
| **Task slot** (Flink) | a share of a TaskManager that runs one parallel slice of a job |
| **TaskManager** (Flink) | a worker process that runs a job's subtasks in its task slots, with their keyed state |
| **Thought** (reasoning) | text the model writes before acting, to work out what to do; no code reads it |
| **Tool call** (action) | a model reply that asks the harness to run a tool, with arguments |
| **Trace** | the record of one run: every model call, tool call, retry and their cost |
| **Watermark** (Flink) | the stream's notion of how far event time has progressed, which closes windows |
| **Window** (Flink) | a group of events by time or count, processed together |
