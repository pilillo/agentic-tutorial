#!/usr/bin/env bash
# Send JSON-lines LogRecords to the log-records topic, and read the results back.
#   deploy/k8s/produce.sh < records.jsonl          # one {"source": ..., "message": ...} per line
#   deploy/k8s/produce.sh --consume                 # print triage-results (Ctrl-C to stop)
set -euo pipefail

NS=log-triage
POD=kafka-dual-role-0
BOOTSTRAP=localhost:9092

if [ "${1:-}" = "--consume" ]; then
  exec kubectl -n "$NS" exec -i "$POD" -- bin/kafka-console-consumer.sh \
    --bootstrap-server "$BOOTSTRAP" --topic triage-results --from-beginning
fi
exec kubectl -n "$NS" exec -i "$POD" -- bin/kafka-console-producer.sh \
  --bootstrap-server "$BOOTSTRAP" --topic log-records
