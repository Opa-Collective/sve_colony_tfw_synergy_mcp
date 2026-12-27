#!/usr/bin/env bash
set -euo pipefail
: "${COLONY_API_URL:=http://127.0.0.1:8080}"
: "${COLONY_API_TOKEN:?COLONY_API_TOKEN required}"
echo "health:"
curl -fsS "$COLONY_API_URL/healthz" | python3 -m json.tool
echo "tasks:"
curl -fsS -H "Authorization: Bearer $COLONY_API_TOKEN" "$COLONY_API_URL/v1/tasks" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))'
# artifact round trip
body="smoke-$(date +%s)-$$"
resp=$(printf '%s' "$body" | curl -fsS -X POST -H "Authorization: Bearer $COLONY_API_TOKEN" -H 'Content-Type: text/plain' --data-binary @- "$COLONY_API_URL/v1/artifacts")
sha=$(printf '%s' "$resp" | python3 -c 'import json,sys; print(json.load(sys.stdin)["sha256"])')
got=$(curl -fsS -H "Authorization: Bearer $COLONY_API_TOKEN" "$COLONY_API_URL/v1/artifacts/$sha")
[[ "$got" == "$body" ]]
echo "artifact round-trip: OK ($sha)"
