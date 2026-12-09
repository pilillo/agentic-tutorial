"""Settings shared by both Python apps: model connection and agent execution options.

Everything environment-specific comes from environment variables, with defaults for a
local Ollama. The Kubernetes manifests set them for the cluster.
"""

from __future__ import annotations

import os

from flink_agents.api.core_options import (
    AgentConfigOptions,
    AgentExecutionOptions,
    ShortTermMemoryTtlUpdate,
)

DEFAULTS = {
    "OLLAMA_BASE_URL": "http://localhost:11434",
    "OLLAMA_MODEL": "qwen3:1.7b",
    "OLLAMA_REQUEST_TIMEOUT": "120",  # seconds; a client timeout on every model call
    "OLLAMA_THINK": "false",  # qwen3 "thinks" by default: much slower on a CPU
}


def setting(name: str) -> str:
    return os.environ.get(name, DEFAULTS[name])


def export_defaults() -> None:
    """Put the defaults in the environment, for ${VARIABLE} expansion in agent.yaml."""
    for name, value in DEFAULTS.items():
        os.environ.setdefault(name, value)


def configure(agents_env) -> None:
    """Agent execution options from docs/production (pages 1, 3)."""
    config = agents_env.get_config()
    # Bound concurrent model calls so a local Ollama server isn't overwhelmed.
    config.set(AgentExecutionOptions.NUM_ASYNC_THREADS, 2)
    # Retry failed model calls: waits 1 s, then 2 s. The default is no retry.
    config.set(AgentExecutionOptions.MAX_RETRIES, 2)
    config.set(AgentExecutionOptions.RETRY_WAIT_INTERVAL, 1)
    # Short-term memory expires 7 days after a source was last seen.
    config.set(AgentExecutionOptions.SHORT_TERM_MEMORY_STATE_TTL_MS, 7 * 24 * 3600 * 1000)
    config.set(
        AgentExecutionOptions.SHORT_TERM_MEMORY_STATE_TTL_UPDATE_TYPE,
        ShortTermMemoryTtlUpdate.ON_READ_AND_WRITE,
    )

    # Action state store: where durable execution records completed model and tool calls,
    # so a recovery returns their stored results instead of calling again (pages 1, 3).
    # Without one there is nothing to replay from. Enabled on the Kubernetes deployments.
    bootstrap = os.environ.get("ACTION_STATE_KAFKA_BOOTSTRAP")
    if bootstrap:
        config.set(AgentConfigOptions.ACTION_STATE_STORE_BACKEND, "kafka")
        config.set(AgentConfigOptions.KAFKA_BOOTSTRAP_SERVERS, bootstrap)
        config.set(AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC, os.environ["ACTION_STATE_TOPIC"])
        config.set(AgentConfigOptions.KAFKA_ACTION_STATE_TOPIC_NUM_PARTITIONS, 1)
