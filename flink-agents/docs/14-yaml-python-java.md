---
title: "Lesson 14: YAML, Python and Java"
description: "One agent, three ways to declare it: the log-triage apps, side by side."
order: 14
---

# Lesson 14: YAML, Python and Java

**Goal:** know the three ways to declare an agent, and when to use which.
**Files:** the log-triage apps in [`python/src/log_triage/`](../python/src/log_triage/) and
[`java/`](../java/): the same agent three times, plus the windowed variant

## The idea

| | YAML | Python API | Java API |
|---|---|---|---|
| Agent | [`yaml_app/agent.yaml`](../python/src/log_triage/yaml_app/agent.yaml) | [`api_app/agent.py`](../python/src/log_triage/api_app/agent.py) | [`LogTriageAgent.java`](../java/src/main/java/org/example/logtriage/LogTriageAgent.java) |
| Actions | `function: log_triage.actions:triage_log` with `trigger_conditions: [input]` | `@action(EventType.InputEvent)` methods | `@Action(EventType.InputEvent)` methods |
| Resources | lists of connections, setups, prompts, tools | `@chat_model_setup`, `@prompt`, `@tool` methods | `@ChatModelSetup`, `@Prompt`, `@Tool` methods |
| Logic | shared Python functions ([`actions.py`](../python/src/log_triage/actions.py)) | the same functions | a Java port ([`TriageLogic.java`](../java/src/main/java/org/example/logtriage/TriageLogic.java)) |
| Runs as | a PyFlink job | a PyFlink job | a Java Flink job (no Python in the JVM) |

The YAML and Python-API apps share one `actions.py`: the YAML file only wires functions to
events and declares resources, so you can read the whole graph in one file. The Python API keeps
everything in code (and is required for `ReActAgent`, lesson 5). Java avoids the embedded
Python interpreter and its constraints entirely (Python < 3.13, the `__main__` trap of
[lesson 1](01-workflow-agent.md), and the `pemja` failure of [lesson 9](09-durable-execution.md)).

## The code

The Python-API declaration of the model, for comparison with the `chat_model_setups` entry of `agent.yaml` (`clazz: ollama`, `connection`, `model: ${OLLAMA_MODEL}`, `temperature: 0`, `think`, `prompt`, `tools`):

<!-- excerpt: ../python/src/log_triage/api_app/agent.py#LogTriageAgent.chat_model -->
```python
@chat_model_setup
@staticmethod
def chat_model() -> ResourceDescriptor:
    return ResourceDescriptor(
        clazz=ResourceName.ChatModel.OLLAMA_SETUP,
        connection="chat_model_connection",
        model=setting("OLLAMA_MODEL"),
        temperature=0,
        think=setting("OLLAMA_THINK").lower() == "true",
        prompt="triage_prompt",
        tools=["lookup_known_issue"],
    )
```

## Run it

See [the project README](../README.md#run-locally-minicluster) for the commands. All three ran
on Kubernetes against the same topic. One difference stood out: the Java app called r5
(connection refused) noise, a missed alert. The Java Ollama setup in 0.4.0 has no temperature and
no native JSON mode, so the "same" agent isn't the same model call. r5 became an eval case.

## What can go wrong

- **Three copies drift.** The prompt exists in Python, YAML and Java; `test_triage_logic.py`
  fails if they differ, and checks the known-issue catalogue the same way.
- **YAML doesn't expand environment variables.** `${OLLAMA_MODEL}` in `agent.yaml` is expanded
  by `yaml_app/main.py` before loading, not by Flink Agents.
- **YAML folds newlines.** A `>-` block turns line breaks into spaces, so the Python prompt is
  written without newlines to stay identical.

## In the other frameworks

- **PydanticAI** and **LangGraph** are Python-first (LangGraph also has a JavaScript version).
  Neither has a declarative agent file like `agent.yaml`.

**Back to:** [the lesson index](index.md)
