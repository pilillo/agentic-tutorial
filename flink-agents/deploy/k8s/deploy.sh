#!/usr/bin/env bash
# Submit one example and wait until its job reaches a terminal or running state.
#   deploy/k8s/deploy.sh yaml|python-api|java-api
# The kind node has limited memory, so run one example at a time:
#   kubectl -n log-triage delete flinkdeployment --all
# The agents use the in-cluster Ollama by default. On a laptop, the model competes with Flink
# and Kafka for the kind node's CPUs and can stall; run Ollama on the host instead:
#   OLLAMA_BASE_URL=http://host.docker.internal:11434 deploy/k8s/deploy.sh python-api
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
case "${1:-}" in
  yaml)       NAME=log-triage-yaml;       FILE=flink-yaml-app.yaml ;;
  python-api) NAME=log-triage-python-api; FILE=flink-python-api.yaml ;;
  java-api)   NAME=log-triage-java-api;   FILE=flink-java-api.yaml ;;
  *) echo "usage: $0 yaml|python-api|java-api" >&2; exit 2 ;;
esac

IN_CLUSTER=http://ollama.log-triage.svc.cluster.local:11434
sed "s#$IN_CLUSTER#${OLLAMA_BASE_URL:-$IN_CLUSTER}#" "$HERE/manifests/$FILE" | kubectl apply -f -
echo "Waiting for $NAME ..."
for _ in $(seq 1 120); do
  state=$(kubectl -n log-triage get flinkdeployment "$NAME" \
    -o jsonpath='{.status.jobStatus.state}' 2>/dev/null || true)
  lifecycle=$(kubectl -n log-triage get flinkdeployment "$NAME" \
    -o jsonpath='{.status.lifecycleState}' 2>/dev/null || true)
  echo "  job=${state:-?} lifecycle=${lifecycle:-?}"
  case "$state" in
    FINISHED|RUNNING) exit 0 ;;
    FAILED) kubectl -n log-triage logs "deploy/$NAME" --tail=100 || true; exit 1 ;;
  esac
  sleep 10
done
echo "Timed out; inspect: kubectl -n log-triage describe flinkdeployment $NAME" >&2
exit 1
