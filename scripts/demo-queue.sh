#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
python=$(command -v python3)
state=$(mktemp -d)
trap 'rm -rf "$state"' EXIT

"$python" - "$state" "$python" <<'PY'
import json
from pathlib import Path
import sys

state = Path(sys.argv[1])
proposal = "proposal:demo:first-run"
queue = {"pull_requests": [], "focus": {"repositories": [{"repository": "example/demo"}]}}
job = """
import json, sys
action = json.load(sys.stdin)
print(json.dumps({"head": action["head"], "outcome": "no_candidate",
                  "evidence": "Disposable qualification fixture completed."}))
"""
policy = {"jobs": {proposal: {"qualify": {"argv": [sys.argv[2], "-c", job]}}}}
for filename, data in (("queue.json", queue), ("demo-policy.json", policy)):
    (state / filename).write_text(json.dumps(data))
PY

"$python" -m delivery.upstream_next "$state" record proposal:demo:first-run candidate \
    --repository example/demo --evidence "Disposable example"
"$python" -m delivery.upstream_loop "$state" --policy "$state/demo-policy.json"

"$python" -m delivery.upstream_loop "$state" --policy "$state/demo-policy.json" --apply >/dev/null
"$python" - "$state" <<'PY'
import json
from pathlib import Path
import sys

path = Path(sys.argv[1]) / "autonomous-loop-receipts.json"
(receipt,) = json.loads(path.read_text()).values()
print("Saved receipt for", receipt["decision"]["action"])
print(json.dumps(receipt["result"], indent=2))
PY
