#!/usr/bin/env bash
# Send JSON-lines LogRecords to the log-records topic, and read topics back.
#   deploy/k8s/produce.sh < python/sample_records.jsonl   # one {"source": ..., "message": ...} per line
#   deploy/k8s/produce.sh --consume                         # print triage-results (Ctrl-C to stop)
#   deploy/k8s/produce.sh --consume triage-dead-letter      # print failed runs
# Each record is keyed by its "source", so all records of a source go to the same
# partition and are read in order (docs/production/04-time.md).
set -euo pipefail

NS=log-triage
POD=kafka-dual-role-0
BOOTSTRAP=localhost:9092

if [ "${1:-}" = "--consume" ]; then
  exec kubectl -n "$NS" exec -i "$POD" -- bin/kafka-console-consumer.sh \
    --bootstrap-server "$BOOTSTRAP" --topic "${2:-triage-results}" --from-beginning
fi
python3 -c '
import json, sys
for line in sys.stdin:
    if line.strip():
        print(json.loads(line)["source"] + "\t" + line.strip())
' | kubectl -n "$NS" exec -i "$POD" -- bin/kafka-console-producer.sh \
  --bootstrap-server "$BOOTSTRAP" --topic log-records \
  --reader-property parse.key=true --reader-property "key.separator=	"
