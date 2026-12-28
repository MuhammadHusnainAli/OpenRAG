#!/usr/bin/env bash
# Checks a running installation from outside, through the gateway. Changes nothing.
#   infra/smoke.sh [http://localhost:5000]
set -uo pipefail
base=${1:-http://localhost:5000}
failed=0

expect() { # status, path
  local got; got=$(curl -s -o /dev/null -w '%{http_code}' "$base$2")
  if [ "$got" = "$1" ]; then echo "ok    $2 $got"; else echo "FAIL  $2: expected $1, got $got"; failed=1; fi
}
check() { # description, command
  if eval "$2"; then echo "ok    $1"; else echo "FAIL  $1"; failed=1; fi
}

expect 200 /
expect 200 /agents                     # a page of the app
expect 200 /api/health/ready
expect 401 /api/me
expect 200 /admin/
expect 401 /api/admin/overview         # there, and closed
expect 401 /api/agents/x/evals/runs    # routes come from the code
expect 404 /api/admin/nothing
expect 404 /api/nothing

check "every answer has a request id" "curl -si $base/api/health/live | grep -qi '^x-request-id: .'"
check "a request id is passed on" "curl -si $base/api/health/live -H 'X-Request-ID: smoke-1' | grep -qi '^x-request-id: smoke-1'"
check "a request that is too large is refused" \
  "[ \$(head -c 1200000 /dev/zero | curl -s -o /dev/null -w '%{http_code}' -X POST --data-binary @- $base/api/admin/invites) = 413 ]"
check "only uploads may be large" \
  "[ \$(head -c 3000000 /dev/zero | curl -s -o /dev/null -w '%{http_code}' -X POST --data-binary @- $base/api/sessions/x/chat) = 413 ]"
# 700 in one go: more than 300 fall into one minute even when it changes in between
check "the rate limit works" \
  "curl -s -Z --parallel-max 20 -o /dev/null -w '%{http_code}\n' '$base/api/admin/overview?[1-700]' 2>/dev/null | grep -q 429"
exit $failed
