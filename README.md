# Delivery Proof

Autonomous software delivery with evidence for each verified change.

Delivery Proof coordinates coding agents on your machine, independently verifies the exact candidate commit, and records the evidence needed to decide what happens next. Follow a change from an outcome contract through implementation, review, CI, and release verification. The repository operator controls merge and deployment.

Formerly Autonomous Delivery Loop.

## Quickstart

Run the local verification pilot against your current commit.

From a clean checkout with Python 3.11 or later:

```sh
revision=$(git rev-parse HEAD)
python3 -m delivery build --revision "$revision" --deployment local-1 --output .adl/bundle
python3 -m delivery stage --contract contracts/pilot.json --bundle .adl/bundle \
  --revision "$revision" --deployment local-1 --output .adl/evidence.json
```

Open `.adl/evidence.json` to see the verification result and the revision and deployment it applies to. Start with the [pilot outcome contract](contracts/pilot.json) to see what the verifier checks.

## Preview an autonomous decision

From the repository root, run:

```sh
sh scripts/demo-queue.sh
```

The script builds a disposable queue, prints the selected `qualify` decision, then runs a local fixture and displays its saved `no_candidate` receipt. It needs Python 3.11 or later and temporary storage. The example uses no GitHub token, agent credentials or network access.

For an existing campaign, preview the recorded queue using the actual policy for that state directory:

```sh
state="$PWD/.adl/upstream-ci"
python3 -m delivery.upstream_loop "$state" --policy "$state/autonomous-loop-policy.json"
```

Preview writes the local plan. [The campaign runbook](docs/ci-follow-up.md#run-the-upstream-work-loop) covers refreshing GitHub evidence and recording decisions. Authenticated GitHub reads and policy-authorized execution require their own configured access.

## See a change through delivery

- [Live delivery record](docs/live-delivery.md) shows how a candidate went from a failed runtime check through repair and independent verification.
- [Upstream delivery examples](docs/upstream-delivery.md#reproduce-the-pvlib-result) include a replayable regression check.
- [Upstream PR follow-up](docs/ci-follow-up.md) covers review, CI, and merge evidence.

## Documentation

Start with the [documentation index](docs/README.md) for hosted verification, operation and recovery, evidence interpretation, and architecture.

## Independently grade and repair a candidate

The trusted workflow is dispatched from reviewed `main`. It verifies that the candidate descends from the policy revision and that all changed paths are permitted. It then probes archived candidate code over loopback in a network-isolated container. The candidate runs as an unprivileged user with the verifier and bundle mounted read-only. The workflow publishes its own receipt even when a behavior check fails.

```sh
gh workflow run trusted-candidate.yml --ref main \
  -f candidate="$candidate_sha" -f contract=named-greeting -f repairs-used=0

python3 -m delivery propose --contract contracts/named-greeting.json \
  --evidence .adl/previous/evidence.json --output .adl/candidate.patch \
  --events .adl/codex.jsonl
```

Inspect the receipt from the exact dispatch, including candidate SHA, policy SHA, deployment, archive digest, and verdict. The operator owns receipt selection, the repair count, PR and merge. Use `gh pr merge --match-head-commit` after checking the current candidate. The proposal subprocess receives no Git remote or release authority.

## Impact evidence and refinement

An optional contract `impact` policy names the independently collected source, metric, cohort, minimum sample count, observation window, and success rate. Give `delivery stage` its receipt with `--impact-evidence`. The receipt binds the same revision and deployment and provides timezone-aware `started_at` and `ended_at` timestamps plus `samples` and `successes`. Missing, mismatched, or immature evidence leaves impact inconclusive even when runtime passes. The pilot contracts exercise HTTP behavior. They require no customer-impact observation.

The [refinement workflow](.github/workflows/refinements.yml) is opt-in. It evaluates parallel HTTP probes and caching the repeated revision read against the current verifier. Promotion requires every live and negative control to pass and at least a 15% median paired improvement. Trial timings and verdicts are downloadable from Actions.
