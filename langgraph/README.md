# LangGraph: incident response

A hands-on tour of [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) built
around one workflow, **incident response**: take an incident opened by the Flink Agents log
triage job, diagnose it, propose a fix, wait for a human to approve, act exactly once, and record
the resolution. Lessons 1–14 cover LangGraph's components one at a time. The
[capstone](docs/15-incident-response.md) puts them together as the middle stage of this
repository's [pipeline](../docs/pipeline.md).

**📖 Follow the [step-by-step guides](docs/index.md):** one page per lesson, with the concept,
the code, real output, what goes wrong, and how PydanticAI and Flink Agents do the same.

## What LangGraph is for

LangGraph runs **workflows over a shared state, saved after every step**. Its strengths are
the ones the other two projects in this repository don't have:

- **pausing for a human** for minutes or days, and resuming in another process (lesson 7);
- **resuming after a crash** without redoing finished steps (lessons 6, 9);
- **inspecting and forking** any past step of a run (lesson 8);
- **explicit control flow** you can draw, test and cap: branches, loops, fan-out,
  subgraphs (lessons 1, 5, 11, 12).

The models and tools come from LangChain (`init_chat_model`, `@tool`, `create_agent`).

## Setup

```bash
uv sync
ollama pull qwen3:1.7b                 # the default model: local, free
uv run pytest -q                       # offline, under a second
```

Every lesson is a runnable module:

```bash
uv run python -m lessons.l01_graph_basics
MODEL=test uv run python -m lessons.l03_llm_structured                 # offline, placeholder answers
MODEL=anthropic:claude-sonnet-5-5 uv run python -m lessons.l03_llm_structured  # needs ANTHROPIC_API_KEY
```

`MODEL=test` uses `TestChatModel` from [lessons/common.py](lessons/common.py), an offline model
in the spirit of PydanticAI's `TestModel`. It calls every tool and returns schema-valid
placeholder data.

Tested with `langgraph` 1.3.0, `langchain` 1.5.3, `langchain-core` 1.9.2,
`langgraph-checkpoint-sqlite` 3.1.3, `langchain-ollama` 1.2.0, Python 3.11. LangGraph changes
quickly: `create_react_agent` from 0.x is deprecated in favour of `langchain.agents.create_agent`.

## The lessons

| # | File | Concept | Key API |
|---|------|---------|---------|
| 1 | [l01_graph_basics.py](lessons/l01_graph_basics.py) | A graph is state + nodes + edges; no model needed | `StateGraph`, `add_node`, `add_edge`, `compile` |
| 2 | [l02_state_and_reducers.py](lessons/l02_state_and_reducers.py) | Parallel writes to one key, and reducers | `Annotated[list, operator.add]`, `add_messages` |
| 3 | [l03_llm_structured.py](lessons/l03_llm_structured.py) | A model call is a node; typed output | `init_chat_model`, `with_structured_output` |
| 4 | [l04_tools.py](lessons/l04_tools.py) | The tool loop by hand, then prebuilt | `bind_tools`, `ToolNode`, `tools_condition`, `create_agent` |
| 5 | [l05_routing.py](lessons/l05_routing.py) | The model classifies, code decides | `add_conditional_edges`, `Command(goto=...)` |
| 6 | [l06_checkpointers.py](lessons/l06_checkpointers.py) | Kill the process, resume the thread; durability modes | `SqliteSaver`, `thread_id`, `durability=` |
| 7 | [l07_human_in_the_loop.py](lessons/l07_human_in_the_loop.py) | Pause for approval across processes | `interrupt()`, `Command(resume=...)` |
| 8 | [l08_time_travel.py](lessons/l08_time_travel.py) | Inspect history, fork from a checkpoint | `get_state_history`, `update_state` |
| 9 | [l09_durable_side_effects.py](lessons/l09_durable_side_effects.py) | Finished tasks aren't rerun; actions still need a key | `@entrypoint`, `@task` |
| 10 | [l10_long_term_memory.py](lessons/l10_long_term_memory.py) | Memory across threads, and how it poisons itself | `SqliteStore`, `Runtime`, `context_schema` |
| 11 | [l11_fan_out.py](lessons/l11_fan_out.py) | One branch per item, decided at run time | `Send`, `max_concurrency` |
| 12 | [l12_subgraphs_and_supervisor.py](lessons/l12_subgraphs_and_supervisor.py) | Graphs as nodes; a supervisor over specialists | subgraphs, `create_agent`, capped loops |
| 13 | [l13_streaming.py](lessons/l13_streaming.py) | Progress and tokens while running | `stream_mode=["updates", "custom", "messages"]` |
| 14 | [tests/test_lessons.py](tests/test_lessons.py) | Test graphs without a model | stubs, `InMemorySaver`, interrupt assertions |
| ★ | [incident_response/](incident_response/graph.py) | The pipeline stage: all of the above | `python -m incident_response run / pending / approve` |

### Results from runs on `qwen3:1.7b` (CPU)

- **Structured output** (lesson 3): every answer was schema-valid, but 2 of 3 plans were wrong.
  The model invented a recent deploy and put a version where the service belongs. Routing in
  code (lesson 5) fixed both.
- **Tools** (lesson 4): with `service: str`, the model passed a class name and then told the
  user, wrongly, that there was no recent deploy. A `Literal` argument fixed it.
- **Durability** (lesson 6): after `kill -9`, `"sync"` resumed at the failed step; the default
  `"async"` had lost the last checkpoints and reran everything; `"exit"` had nothing to resume.
- **Memory** (lesson 10): a past resolution turned `unknown` into the right category, but the
  model stated the old cause ("disk full") as today's fact, and stored it.
- **Fan-out** (lesson 11): 3 branches in parallel took 12.3 s against 13.9 s in sequence on a
  local Ollama.
- **Supervisor** (lesson 12): right for the database outage. For the OOM it picked the wrong
  specialist twice, and only a cap in code ended the loop.
- **Capstone**: diagnosed the postgres outage correctly once the database status was in its
  context, executed the approved failover once, and kept the prompt injection away from the model.

## Testing

```bash
uv run pytest -v      # 26 tests, under a second, no model
```

They include a check that every code excerpt in [docs/](docs/) matches the lessons
(`../docs/sync_excerpts.py`), and that the [pipeline samples](../pipeline/samples/) parse.
