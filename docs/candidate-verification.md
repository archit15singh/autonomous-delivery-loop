# Independently grade and repair a candidate

The trusted workflow is dispatched from reviewed `main`. It verifies that the candidate descends from the policy revision and that all changed paths are permitted. It then probes archived candidate code over loopback in a network-isolated container. The candidate runs as an unprivileged user with the verifier and bundle mounted read-only. The workflow publishes its own receipt even when a behavior check fails.

Set `candidate_sha` to the reviewed candidate commit. Dispatching requires GitHub Actions access. Wait for the run to finish and save its verified receipt to `.adl/previous/evidence.json` before running the local proposal command with Codex.

```sh
gh workflow run trusted-candidate.yml --ref main \
  -f candidate="$candidate_sha" -f contract=named-greeting -f repairs-used=0
```

```sh
python3 -m delivery propose --contract contracts/named-greeting.json \
  --evidence .adl/previous/evidence.json --output .adl/candidate.patch \
  --events .adl/codex.jsonl
```

Inspect the receipt from the exact dispatch, including candidate SHA, policy SHA, deployment, archive digest, and verdict. The operator owns receipt selection, the repair count, PR and merge. Use `gh pr merge --match-head-commit` after checking the current candidate. The proposal subprocess receives no Git remote or release authority.

## Impact evidence and refinement

An optional contract `impact` policy names the independently collected source, metric, cohort, minimum sample count, observation window, and success rate. Give `delivery stage` its receipt with `--impact-evidence`. The receipt binds the same revision and deployment and provides timezone-aware `started_at` and `ended_at` timestamps plus `samples` and `successes`. Missing, mismatched, or immature evidence leaves impact inconclusive even when runtime passes. The pilot contracts exercise HTTP behavior. They require no customer-impact observation.

The [refinement workflow](../.github/workflows/refinements.yml) is opt-in. It evaluates parallel HTTP probes and caching the repeated revision read against the current verifier. Promotion requires every live and negative control to pass and at least a 15% median paired improvement. Trial timings and verdicts are downloadable from Actions.
