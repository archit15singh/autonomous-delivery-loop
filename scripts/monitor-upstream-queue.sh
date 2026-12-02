#!/bin/sh
set -eu

state=${1:?expected upstream state directory}
cd "$(dirname "$0")/.."
python=${DELIVERY_PYTHON:-python3}
board=$(mktemp "$state/.queue-board.XXXXXX")
learning=$(mktemp "$state/.queue-learning.XXXXXX")
roster=$(mktemp "$state/.queue-roster.XXXXXX")
trap 'rm -f "$board" "$learning" "$roster"' EXIT
cat "$state/merge-only-roster.txt" > "$roster"
printf '\n' >> "$roster"
"$python" -m delivery.upstream_next "$state" published >> "$roster"

"$python" -m delivery upstream-ci --file "$roster" \
    --review --output "$board"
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
    --output "$state/queue.json"
mv "$board" "$state/queue-live-board.json"
"$python" -m delivery.upstream_next "$state" refresh
