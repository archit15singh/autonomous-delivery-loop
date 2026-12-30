#!/bin/sh
set -eu

observe_only=false
if [ "${1:-}" = --observe-only ]; then
    observe_only=true
    shift
elif [ "$#" -eq 2 ] && [ "$2" = --observe-only ]; then
    observe_only=true
    set -- "$1"
fi
if [ "$#" -ne 1 ]; then
    echo 'Usage: monitor-upstream-queue.sh STATE [--observe-only]' >&2
    exit 2
fi
state=${1:?expected upstream state directory}
cd "$(dirname "$0")/.."
python=${DELIVERY_PYTHON:-python3}
state=$(cd "$state" && pwd)
if [ -e "$state/campaign.json" ]; then
    observe_only=true
    status=$("$python" - "$state/campaign.json" <<'PYTHON'
import json
import sys

try:
    with open(sys.argv[1]) as stream:
        status = json.load(stream).get("status")
except (OSError, ValueError, AttributeError):
    sys.exit("Cannot read campaign status. Skipping scan.")
print(status)
PYTHON
    )
    case "$status" in
        running|waiting) ;;
        paused|blocked|completed) exit 0 ;;
        *) echo "Invalid campaign status" >&2; exit 2 ;;
    esac
fi
loop_policy=${DELIVERY_LOOP_POLICY:-}
if [ "$observe_only" = true ]; then
    unset DELIVERY_EVENT_RUNNER
    loop_policy=
elif [ -z "$loop_policy" ] && [ -z "${DELIVERY_EVENT_RUNNER:-}" ] &&
    [ -f "$state/autonomous-loop-policy.json" ]; then
    loop_policy="$state/autonomous-loop-policy.json"
fi
if [ -n "${DELIVERY_EVENT_RUNNER:-}" ] && [ -n "$loop_policy" ]; then
    echo 'Set either the event runner or the autonomous loop policy, not both.' >&2
    exit 2
fi

board=$(mktemp "$state/.queue-board.XXXXXX")
learning=$(mktemp "$state/.queue-learning.XXXXXX")
roster=$(mktemp "$state/.queue-roster.XXXXXX")
scan_error=$(mktemp "$state/.queue-scan-error.XXXXXX")
phase=github_scan
attempts=0
reviewers=pending
finish() {
    result=$?
    trap - EXIT
    rm -f "$board" "$learning" "$roster" "$scan_error"
    "$python" - "$state" "$phase" "$attempts" "$result" "$reviewers" <<'PYTHON'
from datetime import datetime, timezone
from pathlib import Path
import sys
from delivery.upstream_next import read, write

state = Path(sys.argv[1])
board = read(state / "queue-live-board.json", [])
report = {"at": datetime.now(timezone.utc).isoformat(), "phase": sys.argv[2],
          "attempts": int(sys.argv[3]), "exit": int(sys.argv[4]), "reviewers": sys.argv[5],
          "board": "fresh" if sys.argv[2] in {"reviewers", "dispatch", "complete"}
          else "stale" if (state / "queue-live-board.json").exists() else "unavailable",
          "cached_merges": sum(row.get("observation") == "cached_merge" for row in board)}
write(state / "queue-scan-health.json", report)
PYTHON
    exit "$result"
}
trap finish EXIT
cat "$state/merge-only-roster.txt" > "$roster"
printf '\n' >> "$roster"
"$python" -m delivery.upstream_next "$state" published >> "$roster"

scan() {
    attempts=$((attempts + 1))
    "$python" -m delivery upstream-ci --file "$roster" --review \
        --previous "$state/queue-live-board.json" --output "$board"
}

if scan 2>"$scan_error"; then
    cat "$scan_error" >&2
else
    status=$?
    cat "$scan_error" >&2
    if grep -Eiq 'rate limit|HTTP 429' "$scan_error"; then
        phase=github_rate_limit
        delay=30
    elif grep -Fq 'GraphQL: Something went wrong while executing your query' "$scan_error"; then
        delay=5
    else
        exit "$status"
    fi
    echo "Retrying the GitHub queue scan once in ${delay}s." >&2
    sleep "$delay"
    scan
fi
phase=queue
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
"$python" -m delivery.upstream_next "$state" refresh >/dev/null
mv "$board" "$state/queue-live-board.json"
phase=reviewers
if "$python" -m delivery.upstream_reviewers "$state" --if-stale >/dev/null; then
    reviewers=current
else
    reviewers=unavailable
    echo 'Reviewer discovery failed. The queue refresh is still available.' >&2
fi
if ! "$python" -m delivery.upstream_merge_paths "$state"; then
    echo 'Merge path refresh failed. The previous report may be stale.' >&2
fi

phase=dispatch
if [ -n "${DELIVERY_EVENT_RUNNER:-}" ]; then
    "$python" -m delivery.upstream_events "$state" --runner "$DELIVERY_EVENT_RUNNER"
else
    "$python" -m delivery.upstream_events "$state"
fi

if [ -n "$loop_policy" ]; then
    "$python" -m delivery.upstream_loop "$state" --policy "$loop_policy" --apply --quiet
fi
phase=complete
