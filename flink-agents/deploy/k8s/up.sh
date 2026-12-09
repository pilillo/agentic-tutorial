#!/usr/bin/env bash
# Local kind cluster with the Flink Kubernetes Operator, Strimzi Kafka, Ollama and the
# two playground images.
#   deploy/k8s/up.sh              # cluster + operators + Kafka + Ollama + images
#   deploy/k8s/deploy.sh <app>    # submit one FlinkDeployment (yaml | python-api | java-api)
#   deploy/k8s/produce.sh         # send JSON records to the log-records topic
#   deploy/k8s/down.sh            # delete the cluster
# Set KIND=/path/to/kind to use a kind binary other than the one on PATH (>= v0.33.0).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
KIND="${KIND:-kind}"
CLUSTER=log-triage
NS=log-triage
FLINK_OPERATOR_VERSION=1.16.1
FLINK_OPERATOR_CHART="https://downloads.apache.org/flink/flink-kubernetes-operator-${FLINK_OPERATOR_VERSION}/flink-kubernetes-operator-${FLINK_OPERATOR_VERSION}-helm.tgz"
STRIMZI_VERSION=1.3.1
STRIMZI_CHART="https://github.com/strimzi/strimzi-kafka-operator/releases/download/${STRIMZI_VERSION}/strimzi-kafka-operator-helm-3-chart-${STRIMZI_VERSION}.tgz"

kind_minor=$("$KIND" version | sed -E 's/^kind v0\.([0-9]+).*/\1/')
if [ "$kind_minor" -lt 33 ]; then
  echo "kind >= v0.33.0 is required (Strimzi 1.3 needs Kubernetes >= 1.32); found: $("$KIND" version)" >&2
  exit 1
fi

if ! "$KIND" get clusters | grep -qx "$CLUSTER"; then
  "$KIND" create cluster --config "$HERE/kind-config.yaml"
fi
kubectl config use-context "kind-$CLUSTER" >/dev/null
kubectl apply -f "$HERE/manifests/namespace.yaml"

# Flink operator: watches only $NS (creates the `flink` service account there). The
# admission webhook is disabled so cert-manager is not needed.
helm upgrade --install flink-kubernetes-operator "$FLINK_OPERATOR_CHART" \
  --namespace flink-operator --create-namespace \
  --set webhook.create=false \
  --set "watchNamespaces={$NS}" \
  --wait --timeout 10m

# Strimzi cluster operator: watches only $NS.
helm upgrade --install strimzi-kafka-operator "$STRIMZI_CHART" \
  --namespace strimzi --create-namespace \
  --set "watchNamespaces={$NS}" \
  --wait --timeout 10m

kubectl apply -f "$HERE/manifests/kafka.yaml"
kubectl apply -f "$HERE/manifests/ollama.yaml"
kubectl apply -f "$HERE/manifests/flink-storage.yaml"

docker build -t log-triage-python:0.2.0 -f "$HERE/docker/python.Dockerfile" "$ROOT/python"
docker build -t log-triage-java:0.2.0 -f "$HERE/docker/java.Dockerfile" "$ROOT/java"
for image in log-triage-python:0.2.0 log-triage-java:0.2.0; do
  # `kind load` can fail with "failed to detect containerd snapshotter" (seen after a node
  # restart); importing into the node's containerd directly does the same.
  "$KIND" load docker-image --name "$CLUSTER" "$image" ||
    docker save "$image" | docker exec -i "$CLUSTER-control-plane" \
      ctr -n k8s.io images import --snapshotter overlayfs -
done

kubectl -n "$NS" wait kafka/kafka --for=condition=Ready --timeout=10m
kubectl -n "$NS" wait kafkatopic/log-records kafkatopic/triage-results kafkatopic/triage-dead-letter \
  --for=condition=Ready --timeout=5m
kubectl -n "$NS" rollout status deploy/ollama --timeout=10m
# The model the agents use (log_triage.config / LogTriageAgent): about 1.4 GB, kept on the
# ollama-models volume.
kubectl -n "$NS" exec deploy/ollama -- ollama pull "${OLLAMA_MODEL:-qwen3:1.7b}"

echo "Ready. Submit an example with: $HERE/deploy.sh yaml|python-api|java-api"
