#!/usr/bin/env bash
# Run the whole pipeline locally, one stage after the other:
#
#   1. Flink Agents   triages flink-agents/python/sample_records.jsonl, opens incidents
#   2. LangGraph      diagnoses each incident, pauses for approval, acts, records resolutions
#   3. PydanticAI     answers the on-call engineer's questions about them
#
# Needs: Ollama with qwen3:1.7b, JAVA_HOME (JDK 17), uv, and `uv sync` done in each project
# (flink-agents/python needs a pyenv/system Python 3.11, see its README).
#
#   pipeline/run_local.sh                    # stops after stage 2 if something waits for approval
#   pipeline/run_local.sh --approve-as dana  # approves every pending proposal as "dana"
#
# Output goes to pipeline/out/ (the same three files as pipeline/samples/).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/pipeline/out"
APPROVER=""
[[ "${1:-}" == "--approve-as" ]] && APPROVER="${2:?name}"
mkdir -p "$OUT"
rm -f "$OUT"/*.jsonl "$OUT"/*.db

echo "== 1. Flink Agents: log triage"
(
  cd "$ROOT/flink-agents/python"
  LOG_TRIAGE_INCIDENTS="$OUT/incidents.jsonl" uv run python -m log_triage.api_app.main \
    --input sample_records.jsonl 2>/dev/null | grep '^{' > "$OUT/triage_results.jsonl"
)
echo "   $(wc -l < "$OUT/triage_results.jsonl") triage results, $(wc -l < "$OUT/incidents.jsonl") incidents"

echo "== 2. LangGraph: incident response"
export INCIDENT_RESPONSE_DIR="$OUT" RESOLUTIONS_FILE="$OUT/resolutions.jsonl" ACTIONS_FILE="$OUT/actions.jsonl"
cd "$ROOT/langgraph"
uv run python -m incident_response run --samples "$OUT"
PENDING=$(uv run python -m incident_response pending | grep -o '^INC-[0-9a-f]*' || true)
if [[ -n "$PENDING" ]]; then
  uv run python -m incident_response pending
  if [[ -z "$APPROVER" ]]; then
    echo "   waiting for approval: run 'cd langgraph && INCIDENT_RESPONSE_DIR=$OUT RESOLUTIONS_FILE=$OUT/resolutions.jsonl"
    echo "   ACTIONS_FILE=$OUT/actions.jsonl uv run python -m incident_response approve <id> --by <you>', then rerun stage 3:"
    echo "   cd pydantic-ai && PIPELINE_DIR=$OUT uv run python -m lessons.l17_oncall"
    exit 0
  fi
  for id in $PENDING; do uv run python -m incident_response approve "$id" --by "$APPROVER"; done
fi
uv run python -m incident_response resolutions

echo "== 3. PydanticAI: on-call assistant"
cd "$ROOT/pydantic-ai"
PIPELINE_DIR="$OUT" MODEL="${MODEL:-ollama:qwen3:1.7b}" uv run python -m lessons.l17_oncall
