# Verify an upstream fix

## Generate a local candidate

For an upstream project, start with a local checkout, the full base SHA, an
operator-written task and the paths the worker may change. Run the factory
from its own checkout. Use a new output directory per attempt.

```sh
python3 -m delivery upstream-propose --repo /path/to/upstream \
  --base "$BASE_SHA" --brief task.md --allow src/example.py \
  --allow tests/test_example.py --subagents 1 --output .adl/upstream/attempt-1
```

Inspect `candidate.patch` and `proposal.json`. Apply the patch to a branch at
the specified base, commit it, and give that candidate SHA to `upstream-replay`.
The proposal command leaves the upstream checkout and its branch untouched.
For token usage, run `python3 -m delivery.codex_usage .adl/upstream/attempt-1/events.jsonl`.


The Codex [upstream PR skill](../.agents/skills/upstream-pr/SKILL.md) covers issue intake, reproduction, patch review, and the evidence to include in a PR. It supports the [official Pstack skills](https://github.com/cursor/plugins/blob/main/pstack/README.md) through the local Codex adapters.

The replay command checks the base and candidate in detached worktrees, one at a time. It applies only the regression fixture to the base. The base must fail with the expected output and the exact candidate must pass with its expected output. The command records both exits, the revisions, the contract digest, and the log digests. A timeout or unexpected output leaves the case unverified.

## Run a case

Use a contract you have reviewed. The command runs that contract's argument list as the current user. For hosted contributions, keep the contract and workflow in the ADL repo and run the replay in a job with read-only repository permissions.

```sh
python3 -m delivery upstream-replay \
  --repo /path/to/upstream-checkout \
  --contract contracts/upstream/act-6236.json \
  --output .adl/act-6236-replay
```

For a PR already on GitHub, add `--runs /path/to/factory-runs --pr PR_URL` to
`upstream-replay` to index the replay without drafting or editing a PR.
Indexing requires a full local readiness profile. Use `upstream-prepare`
with `--browser-proof` when the profile requires browser evidence.

The source checkout must contain both full revisions. Install the toolchain named by the upstream repo before the run. Choose a new output directory for each attempt. Inspect `before.log`, `after.log`, and `receipt.json` in that directory.

For a verifier maintained outside the upstream checkout, list its files under
`replay_inputs` as a map from contract-relative paths to lowercase SHA-256
digests. For example, set `"replay_inputs": {"probe.py": "<sha256>"}` and use
`["python3", "{inputs}/probe.py"]` in the reproduction or readiness commands.
Include any local fixture files the probe reads. ADL checks the declared
bytes, executes the copied inputs, and stores them alongside their original
contract in `replay-inputs/`. Run the archived `replay-inputs/contract.json`
with a fresh output directory to repeat the replay with the same inputs.
The run index validates the archived bundle before recording its digests.
Existing contracts can still use tests in the pinned checkout and the
toolchain remains an operator prerequisite.

When a test and its fix share a file, put just the reviewed test hunks in a
patch listed under `replay_inputs`. Set `regression_patch` to that filename
and set `regression_paths` to an empty list. ADL applies the patch to the
baseline and checks that it is present on the exact candidate. It rejects
patches that touch unrelated files or apply the entire candidate. Review
the patch itself to confirm that the baseline receives only test code.

Keep the workflow's explicit Bash shell when adding hosted replays. GitHub Actions enables `pipefail` for `shell: bash`, so a failing replay still fails the job when its output is piped through `tee`. Check the expected diagnostics in the raw logs before treating a hosted result as verified. [GitHub Actions shell behavior](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#defaultsrun-shell).

The [act case](../contracts/upstream/act-6236.json) uses a real HTTP client and a loopback daemon fixture. [The hosted workflow](../.github/workflows/upstream-evidence.yml) publishes the same replay with its raw logs. The [pull request](https://github.com/nektos/act/pull/6265) uses a two-row table to show where the auth header changed.

The [composite action case](../contracts/upstream/act-2517.json) uses the same replay job to verify an error-handling regression. The [Herdr Core clock case](../verification/herdr-core-302.sh) builds both versions of an existing test. It runs each with normal clocks and with a Linux time namespace that moves the boot clock ahead. Its logs show which failure the verifier expected and record the exact checkouts.

The [Herdr Core reconnect case](../verification/herdr-core-305.sh) starts two isolated cores and checks a viewer's scrollback after the relay reconnects. Both builds run the same regression test. The baseline must fail on the scrollback assertion, and the candidate must pass. The workflow uploads the revisions, logs, and exit codes.


## Prepare a PR

Develop in an isolated checkout with the repo’s pinned toolchain and dependencies. Reproduce the issue locally through the affected CLI, browser, service, SDK, or documentation example before editing. Keep fixture data and services isolated from the user's settings and running services.

Choose the checks that cover the most likely regressions. Use the issue reproduction, one representative unchanged flow, and the boundary or error path most exposed by the diff. Consider configuration precedence, platform differences, retries, cleanup, and concurrency when they affect the changed path. Run the relevant existing suite. Record concrete limits. A hosted run can add coverage for another platform.

Extend the [replay contract](../contracts/upstream/act-2708.json) with a local readiness profile. Use `name`, `command` (argument list), and `contains` (expected output) for each setup, control, and suite check. Give each control a `kind`. Commands must assert behavior before returning 0. For an expected rejection, have the probe validate the error and return 0 when it matches. The reproduction uses the existing `before` and `after` expectations. If an external probe needs no test-only patch, set `regression_paths` to an empty list.

```json
{
  "readiness": {
    "live_entrypoint": "Built CLI reads the selected config",
    "setup": {"name": "Build locked dependencies", "command": ["./check.sh", "setup"], "contains": "build ready"},
    "controls": [
      {"kind": "normal", "name": "Default config still loads", "command": ["./check.sh", "default"], "contains": "default loaded"},
      {"kind": "failure", "name": "Invalid config reports its path", "command": ["./check.sh", "invalid"], "contains": "path verified"}
    ],
    "exclusions": {"boundary": "Input length and parsing are unchanged"},
    "suite": {"name": "Config integration suite", "command": ["./check.sh", "suite"], "contains": "config suite passed"}
  }
}
```

1. Fill the upstream PR template with the issue, cause, and change. Include any required contributor fields.
2. Reserve a reviewer-accessible HTTPS location for sanitized logs and the receipt.
3. Run the gate from the factory checkout. Use a fresh output directory.

   ```sh
   python3 -m delivery upstream-prepare --repo /path/to/checkout \
     --contract /path/to/contract.json --template /path/to/pr-template.md \
     --evidence-url https://example.com/replay --output .adl/issue-readiness
   ```

4. Review and publish the receipt and relevant logs. Check that the evidence URL resolves and that the body accurately describes the tested scenarios and limits.
5. Open the PR with the generated `pr.md` once the published branch matches the verified SHA. If a check fails or the head changes, keep the receipt, fix the failure, and replay the exact head before presenting it as verified.

The command provisions both detached worktrees, runs the live comparison and controls on both, and runs the existing suite on the candidate. It records the execution platform, commands, signals, and log digests. It writes `pr.md` only when all checks pass and the local head still matches. The operator owns test selection, evidence publication, and the GitHub submission.

Browser proofs are bound to the declared base and candidate. PR preparation archives the receipt and four screenshot files captured during validation. The run index records the checked browser baseline in `provenance.browser_base`. When a historical browser run lacks this field, refresh the portfolio using the run index and repeat `upstream-prepare` with `--browser-proof`, `--pr`, and `--runs` in a fresh output directory. This creates a new indexed run with verified provenance for the current revisions.

## Run an isolated Lima test realm

Use Lima 2 or newer on a host that can boot Linux guests. ADL creates, starts
and removes each guest. The [default image](../verification/test-realm.yaml)
uses Alpine with Git. Pass a reviewed local template with `--realm PATH` for a
different distro, toolchain or service setup. Pin the image digest and use
plain mode with all host integration disabled. Allow disk space for Lima's
image cache and guest disk. The guest may reach the network for package
downloads, so use a trusted network and run only reviewed test commands.

Before writing the patch, reproduce the issue with a small baseline contract.

```json
{
  "revision": "<full observed SHA>",
  "setup": {"name": "Locked dependencies", "command": ["sh", "setup.sh"], "contains": "ready"},
  "command": ["sh", "reproduce.sh"],
  "expected": {"exit": 7, "contains": "specific unexpected result"},
  "timeout_seconds": 180
}
```

```sh
python3 -m delivery upstream-reproduce --repo /path/to/checkout \
  --contract reproduction.json --output .adl/issue-before
```

Use a fresh output directory and a locally committed revision to test an
intermediate fix in a new guest. The reproduction command also accepts an
expected success. Continue the scoped patch workflow above, then add
`--realm` to `upstream-replay` or `upstream-prepare`. The final verifier runs
the same regression and setup in separate baseline and candidate guests,
along with controls and the candidate suite from the readiness profile.
Only the selected commit and its tree are transferred. Worktrees, Git config,
checkout credentials and host environment variables stay on the host. Keep
runtime install and fixture commands in the reviewed contract or template.

Inspect `realm.json` for the image, guest platform, revisions and cleanup.
Receipts bind the JSON and logs by digest. If the process was killed and
cleanup remains pending, use the same Lima home to inspect the exact
`adl-realm-…` instance recorded there and remove it with
`limactl delete --force NAME`. An unconfirmed teardown leaves the comparison
unverified. Raw logs remain local. Review and upload the relevant artifacts
to the HTTPS evidence destination before linking them in a PR.

### Use the realm in the campaign loop

After qualification, set the subject's `verify`, `repair` and
`verify_candidate` jobs in `autonomous-loop-policy.json`. Use absolute paths
and an optional `template` for the reviewed Lima YAML. Keep the existing
writer job if it already produces the scoped repair.

```json
{
  "verify": {
    "adapter": "test_realm",
    "repo": "/path/to/checkout",
    "contract": "/path/to/reproduction.json",
    "revision": "<full observed SHA for an issue without a PR>"
  },
  "repair": {
    "adapter": "test_realm",
    "repo": "/path/to/checkout",
    "contract": "/path/to/repair.json",
    "revision": "<full observed SHA for an issue without a PR>"
  },
  "verify_candidate": {
    "adapter": "test_realm",
    "repo": "/path/to/candidate-checkout",
    "contract": "/path/to/readiness.json",
    "base": "<full baseline SHA for an issue without a PR>",
    "body_template": "/path/to/pr-template.md",
    "evidence_url": "https://example.com/published-evidence"
  }
}
```

The verify phase requires the reported failure and hands its receipt path to
the repair job in `proof.evidence`. A realm repair contract supplies
`revision`, `allowed_paths`, `command`, `contains`, a commit `message`
and optional `setup` and `timeout_seconds`. The reviewed command edits
within a fresh guest and must exit successfully with its expected signal.
ADL checks the patch's scope again on the host and creates the candidate in
Git without moving a branch or touching the working tree. Configure the
host Git author identity first. Candidate verification uses that exact
commit and the observed base. Omit `candidate` from the loop's readiness
contract to let the loop fill it with the committed result. Supply an
optional `browser_proof` for UI contracts. Attempts live under `realm-runs/` in the
campaign directory. The authorized `github_branch` publisher uses the
generated body for a new PR. For an existing PR, enable
`post_realm_evidence` on its publication job and in `authorized_writes` to
post the summary once per base and candidate. This posts the summary and
evidence link. Artifact upload follows the operator's approved destination.

Pinned input files and regression patches run in local checkouts. Lima guests do not mount these host files. Use a self-contained contract for a VM replay.
