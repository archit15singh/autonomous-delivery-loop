#!/bin/sh
set -eu

state=${1:?expected upstream state directory}
cd "$(dirname "$0")/.."
python=${DELIVERY_PYTHON:-python3}
board=$(mktemp "$state/.queue-board.XXXXXX")
learning=$(mktemp "$state/.queue-learning.XXXXXX")
roster=$(mktemp "$state/.queue-roster.XXXXXX")
scan_error=$(mktemp "$state/.queue-scan-error.XXXXXX")
trap 'rm -f "$board" "$learning" "$roster" "$scan_error"' EXIT
cat "$state/merge-only-roster.txt" > "$roster"
printf '\n' >> "$roster"
"$python" -m delivery.upstream_next "$state" published >> "$roster"

if "$python" -m delivery upstream-ci --file "$roster" \
    --review --output "$board" 2>"$scan_error"; then
    cat "$scan_error" >&2
else
    status=$?
    cat "$scan_error" >&2
    if ! grep -Fq 'GraphQL: Something went wrong while executing your query' "$scan_error"; then
        exit "$status"
    fi
    echo 'Retrying the GitHub queue scan once after a transient GraphQL error.' >&2
    sleep 5
    "$python" -m delivery upstream-ci --file "$roster" --review --output "$board"
fi
if "$python" - "$board" "$state" <<'PY'
import json
from pathlib import Path
import sys
import time

board, state = map(Path, sys.argv[1:])
current = state / "merged-learning.json"
prior = state / "queue.json"
if not current.exists() or time.time() - current.stat().st_mtime >= 7 * 86400:
    sys.exit(0)
known = set()
report = json.loads(current.read_text())
for repository in report["repositories"]:
    known.update(pr["url"].casefold() for pr in repository["pull_requests"])
previous = json.loads(prior.read_text())["pull_requests"] if prior.exists() else []
known.update(row["url"].casefold() for row in previous if row["state"] == "MERGED")
new = any(row["state"] == "MERGED" and row["url"].casefold() not in known
          for row in json.loads(board.read_text()))
sys.exit(0 if new else 1)
PY
then
    "$python" -m delivery upstream-learn --holds "$state/engagement-holds.json" --output "$learning"
    mv "$learning" "$state/merged-learning.json"
fi
if [ -f "$state/focus.json" ]; then
    set -- --focus "$state/focus.json"
else
    set --
fi
"$python" -m delivery upstream-queue "$@" --board "$board" --roster "$roster" \
    --priorities "$state/ranked-targets-20261122.tsv" --learning "$state/merged-learning.json" \
    --holds "$state/engagement-holds.json" --hold-pr https://github.com/nektos/act/pull/6265 \
    --output "$state/queue.json" >/dev/null
mv "$board" "$state/queue-live-board.json"
"$python" -m delivery.upstream_next "$state" refresh >/dev/null
if ! "$python" -m delivery.upstream_reviewers "$state" --if-stale >/dev/null; then
    echo 'Reviewer discovery failed. The queue refresh is still available.' >&2
fi

loop_policy=${DELIVERY_LOOP_POLICY:-}
if [ -z "$loop_policy" ] && [ -z "${DELIVERY_EVENT_RUNNER:-}" ] &&
    [ -f "$state/autonomous-loop-policy.json" ]; then
    loop_policy="$state/autonomous-loop-policy.json"
fi
if [ -n "${DELIVERY_EVENT_RUNNER:-}" ] && [ -n "$loop_policy" ]; then
    echo 'Set either the event runner or the autonomous loop policy, not both.' >&2
    exit 2
fi
if [ -n "${DELIVERY_EVENT_RUNNER:-}" ]; then
    "$python" -m delivery.upstream_events "$state" --runner "$DELIVERY_EVENT_RUNNER"
else
    "$python" -m delivery.upstream_events "$state"
fi

if [ -n "$loop_policy" ]; then
    "$python" -m delivery.upstream_loop "$state" --policy "$loop_policy" --apply --quiet
fi
