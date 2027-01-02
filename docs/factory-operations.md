# Factory operations

## Local Codex workers

Authenticate the CLI on the machine running the factory. The factory invokes
`codex exec --json` there and uses the CLI’s model provider for inference.
Writers work in disposable local checkouts with workspace-write permissions.
Cold reviews read the exact base checkout. The semantic judge receives findings
and maintainer evidence in a fresh, tool-disabled session. GitHub Actions checks
published code; the factory rejects agent launches on GitHub-hosted runners.

From a clean checkout, point the writer at an approved contract. Choose a new
output directory for each attempt.

```sh
run=.adl/local-attempt-1
mkdir -p "$run"
python3 -m delivery propose --contract contracts/named-greeting.json \
  --events "$run/writer.jsonl" --output "$run/candidate.patch" \
  --recipe-output "$run/recipe.json" --subagents 1
python3 -m delivery.codex_usage "$run/writer.jsonl" --require-parent-capture
```

`--subagents` permits zero to four concurrent local child agents at depth one.
The default is zero. For owned issues, pass the same limit to `factory approve-issue`
and `factory issue-run`. Changing the limit changes the approval identity.
The parent owns the patch and the factory checks every changed path. A successful
writer exit alone does not verify the product.

The JSONL stream and its `.stderr` file are private operator artifacts. A
delegated attempt also writes `.sessions.json`, which binds the stream’s digest
to its parent thread, child thread IDs and local Codex rollout paths. Capture
supports the Codex 0.170 native ledger. Missing, interrupted or incompatible
session evidence leaves the aggregate unknown. Review-loop invocations save
their streams under `.adl/review-transcripts/` in the invoking workspace.

For a price estimate, pass `--rates rates.json` to `delivery.codex_usage`.
Supply `uncached_input`, `cached_input` and `output` as USD prices per million
tokens for the selected model. Cached tokens are part of the input count. The
report separates observed tokens, estimates and billed cost. Actual subscription
or API charges require billing evidence. Owned-issue indexing can read the same
prices from `codex-rates.json` in the attempt directory. Keep raw transcripts
local when publishing PR evidence.


The factory uses the existing Codex executor and the upstream action ledger. The new commands add evidence checks, trusted workflow steps, and an owned staging publisher. Run them from the checkout containing the reviewed factory code.

## Verify the judge and classify failures

```sh
python3 -m delivery factory self-check
python3 -m delivery factory classify head-checks.json base-checks.json
python3 -m delivery factory --output .adl/upstream-ci/portfolio.json portfolio \
  .adl/upstream-ci/current.json .adl/upstream-ci/actions.json
```

The control suite drives the actual HTTP verifier with positive and negative observations. For CI comparisons, provide two independent check receipts with `revision`, `environment`, `complete` and `failures`. The head receipt also gives `base`. Each failure has `check`, `test`, and a stable `signature` from the trusted check output. Match environment and baseline identity before attributing a failure. Partial log coverage leaves the result inconclusive.

The portfolio combines current CI, reviews, proposals, uncertain pushes and merge information. Supply `--evidence` with an array of evidence entries carrying `pr` and exact `head` to attach reproduction, control, or browser artifacts. Use `adoption events.json` for an append-log export. Each entry names `subject`, exact `revision`, an ISO timestamp with timezone in `at`, and an `event` from proposed, verified, published, merged, declined, reverted, released.

## Route work and pass evidence across roles

```sh
python3 -m delivery factory intake issue-facts.json --github-issue https://github.com/OWNER/REPO/issues/123
python3 -m delivery factory handoff pr-record.json findings.json
```

Record contributor policy, scope, reproduction, and an `acceptance` object with `expected`, `control`, and `boundary`. Provide `policy_checked` and `scope_agreed` booleans. The live option rechecks PR links, issue state, and assignment before scheduling. Keep maintainer-owned requirements and broader duplicate searches in the intake facts. Each review finding carries a head, disposition, and reproduction if confirmed. Use the generated handoff when a second Codex pass is warranted.

The reviewed outcome contract accepts the same three optional examples as strings. Codex receives them alongside the executable probes. Use `delivery propose --recipe-output FILE` to record the exact model, CLI version, skill digest, reviewed contract digest, time budget, and sandbox settings with its patch and event log.

## Run a pinned workflow

```sh
python3 -m delivery factory workflow plan.json --repo /path/to/checkout \
  --state .adl/factory-run --tier full
```

A trusted plan has `version: 1`, an exact `revision`, and ordered `steps`. A step has a unique `id`, a `kind` of `command` or `approval`, and a minimum `tier` of fast, full, or deep. Commands use an `argv` array, optional `timeout`, and optional `test_count_pattern` with one count capture. Declare any output files in `artifacts` and deterministic repeatability with `retry_safe: true`. Use `pin` for tool locks and skill files inside the checkout and `recipes` for model, skill, and budget declarations. Only operator-reviewed plans may supply commands.

The runner records platform, interpreter and Git versions. A matching workflow can reuse successful logs and declared artifact digests. It distinguishes approval, product failure, infrastructure failure, and uncertain interrupted effects. A retry-safe step has separate product and infrastructure ceilings. Use fast checks in the edit loop and deeper stages for wider changes. For caching expensive setup, use the environment and pinned file digests as dependency cache inputs. The runner checks the Git revision after each command. A clean commit change fails the step and stops the plan. Checkpoints created before this guard must be started again. Resume and approval always require the exact original plan and revision. At a pause, save the emitted `approval_request` object to an operator-controlled file and pass it as `--approval`. A changed revision or plan requires a new review.

For merge collisions, run `factory merge-preview --base SHA --candidate SHA` in the owned repository. It computes the combined Git tree and reports conflicts without moving a branch. Create a temporary commit from that tree and run an independent test plan on that exact checkout before deciding to merge overlapping changes.

## Browser proof and live rollout evidence

### Run the hosted sandbox from a workstation

Push the exact candidate commit to a branch in this owned repository first.
Use an authenticated GitHub CLI with permission to dispatch workflows.

```sh
python3 -m delivery factory hosted-runtime start --revision "$REVISION" \
  --contract pilot --state .adl/hosted-runtime/run-1
python3 -m delivery factory hosted-runtime collect --state .adl/hosted-runtime/run-1
```

The state directory reserves one dispatch. If the network loses the dispatch
response, check Actions for the run before attempting another. Collection
returns exit 3 while the run is pending, 0 for verified signed evidence, and 1
for a failed or inconclusive run. Read the numbered HTTP and Compose receipts
and diagnostic logs in the state directory. The command exercises the owned
pilot on a disposable GitHub runner. It does not publish staging.

### Run the Docker-free Mac pilot

Use Lima with its containerd runtime. Create a dedicated VM once and start it
before running the pilot.

```sh
limactl create --name=adl-runtime --mount-none --cpus=2 --memory=3 --disk=12 \
  --tty=false template:default
limactl start --tty=false adl-runtime
python3 -m delivery factory lima-pilot --revision "$REVISION" \
  --state .adl/lima-pilot/run-1
```

The runner requires the dedicated VM with host mounts and SSH forwarding disabled.
It transfers the exact Git service source, starts pinned Redis and Python images
using nerdctl, and runs HTTP probes from a separate verifier container. The three
containers share a network namespace with only loopback. The runner reads the
backing Redis counter, captures the API logs, and confirms per-run teardown.
Use the same state directory and `--cleanup-only` to reconcile an interruption.
After a run, stop the dedicated VM with `limactl stop adl-runtime`. The hosted
command issues the independent attestation used by staging.

Install the browser tools in the dedicated Lima VM and authenticate the Codex CLI on the host.

```sh
limactl shell --preserve-env=false --tty=false --workdir /tmp adl-runtime sh -s \
  < verification/lima-pilot-tools.sh
codex login status
python3 -m delivery factory lima-repair --revision "$REVISION" \
  --state .adl/lima-repair/run-1 --browser
```

After a verified product failure and confirmed cleanup, the host runs one
time-limited Codex worker in a disposable local checkout. ADL checks the patch
against the approved paths, creates a candidate commit, and verifies that commit
in a fresh Lima stack. The guest needs only the product and verification tools.
Inspect `repair.json`, the two runtime receipts and the local attempt transcript.

With `--browser`, Chromium clicks through the jobs UI. The API pushes a job to
Redis, a separate worker consumes it, and only that worker can write the
SQLite volume. The verifier reads the SQLite row independently and confirms
the queue drained. The receipt binds the screenshot digest and job ID to the
exact revision. Use `lima-pilot --browser` to run this path on its own.

### Run the disposable Redis pilot

On a disposable Linux runner, pass the local Docker socket. For a dedicated
Colima profile, pass that profile's socket. Run from the reviewed factory
checkout with the candidate commit available in Git.

```sh
python3 -m delivery factory compose-preflight --socket "$DOCKER_SOCKET" \
  --state .adl/compose-pilot/run-1
```

The preflight reports free space on the state volume, Docker and Colima
availability, and the selected Engine and Compose versions. It exits unsuccessfully
with specific blockers when the runner is unready. It creates no project or run
state. On the Mac, point `DOCKER_SOCKET` at the dedicated Colima profile socket.
On Linux CI, use `/var/run/docker.sock`. Allow space inside the Colima VM for
image pulls and builds as well.

```sh
python3 -m delivery factory compose-pilot --socket /var/run/docker.sock \
  --revision "$(git rev-parse HEAD)" --state .adl/compose-pilot/run-1 \
  --runs .adl/factory-runs
```

Use a fresh state directory for each run. The command builds the exact service
source into an image, verifies two counter increments against Redis, and records
the observation, Redis readback, and cleanup in `runtime.json`. Add `--retry-start` to approve one
retry if the Compose start command times out. Inspect `final.log` for project
status and diagnostics. An unconfirmed cleanup exits unsuccessfully even when
the HTTP probes passed.

After an interruption, rerun with `--socket` and `--state` set to the original
values and pass `--cleanup-only`. This reconciles the existing project without
deploying it again. The receipt still records whether verification completed.
The runner requires 512 MiB of free host disk as a minimum. The Docker engine
also needs enough space for the images and build cache. Use Docker Engine 28
or later for the isolated bridge. The API and Redis share that bridge. A
separate probe relay publishes only the three verification routes on loopback.

The main-owned **Trusted candidate** workflow runs this check after the reviewed
HTTP contract passes. Its `trusted-compose-<run>-<attempt>` artifact carries the
receipt and diagnostics. The manifest binds the Compose image and receipt to the
exact candidate and factory revision. Missing runtime evidence or unresolved
cleanup prevents staging publication. The staging deployment has its own identity
and observation.

See [Runtime operations in the factory](runtime-operations-design.md) for the
design and later phases.

### Verify a Kubernetes rollout and rollback

Use a loopback kind context whose name begins with `kind-adl-`. Build the
reviewed Dockerfile with the exact `pilot/service.py` from Git and load the image
as `adl-kube:<full SHA>`. The [CI workflow](../.github/workflows/runtime-operator.yml)
shows the image build and cluster setup. Add `--rollback-revision <full SHA>`
after loading the previous image to rehearse restoring it. The pilot verifies
that Redis retains its state across the API rollout. Use `--retry` to enable one
Redis restart after a readiness timeout.

```sh
python3 -m delivery factory kube-pilot --kubeconfig "$CONFIG" --context kind-adl-dev \
  --state .adl/kube/run-1 --revision "$REVISION" --image "adl-kube:$REVISION"
```

If interrupted, repeat with the same kubeconfig, context and state and add
`--cleanup-only`. Reconciliation checks cluster identity and namespace
ownership, and deletion includes a namespace UID precondition.

For an approved production context, use a trusted kubeconfig and a read-only
identity that can get the deployment, list its pods and events, and read logs.
Save the result to an operator-controlled path. Treat the returned logs as
potentially sensitive. Production mutations belong to the separately
authorized deployment pipeline.

```sh
python3 -m delivery factory --output .adl/diagnostics.json kube-diagnostics \
  --kubeconfig "$CONFIG" --context "$CONTEXT" --namespace "$NAMESPACE" --deployment "$DEPLOYMENT"
```

### Approve cloud provisioning and teardown

OpenTofu rehearses the lifecycle without cloud credentials using `--backend local`.
Use `--backend aws --account "$SANDBOX_ACCOUNT" --region "$REGION"` on the
planning commands for the AWS SSM sandbox fixture. Use a sandbox identity with
permissions scoped to `/adl-sandbox/*`, and keep the private state directory and
approval file under operator control. The tool binds the saved plan, state,
provider lock and factory policy. It checks the AWS caller's account and rejects
reusing a plan. After an interrupted apply, run `cloud-pilot reconcile` with the
same state directory to check the existing reservation and observed outcome
without reapplying. Keep the state and plan private.

```sh
python3 -m delivery factory cloud-pilot create --backend local --state "$STATE"
# Read plan.json and review the saved plan with tofu -chdir="$STATE" show reviewed.tfplan.
python3 -m delivery factory cloud-pilot approve --state "$STATE" --approval "$APPROVAL"
python3 -m delivery factory cloud-pilot apply --state "$STATE" --approval "$APPROVAL"
python3 -m delivery factory cloud-pilot destroy --backend local --state "$STATE"
# Review the destroy plan and record a fresh approval before applying it.
python3 -m delivery factory cloud-pilot approve --state "$STATE" --approval "$APPROVAL"
python3 -m delivery factory cloud-pilot apply --state "$STATE" --approval "$APPROVAL"
```

Use `node verification/browser-proof.mjs SPEC OUTPUT PLAYWRIGHT_MODULE BROWSER` with a pinned Playwright Core module and a local Chromium binary. The spec has two loopback deployments in `before` and `after` with `origin`, `revision`, and `deployment`. Supply `primary` and `control` scenarios with a URL `path`, a list of click or fill steps, and an `assert` containing selector and expected before/after text. Serve `/_revision` from each deployment. The command writes four screenshots, console results, and image digests. Include them as declared workflow artifacts. [Playwright browser API](https://playwright.dev/docs/api/class-browsertype)

For Argo, export the real AnalysisRun with a read-only Kubernetes identity and run `factory analysis RUN.json --contract CONTRACT --revision SHA --deployment ID --uid UID`. The run must be annotated with `adl/revision` and `adl/deployment`. The reviewed impact contract supplies the metric and observation floor. A completed run with matching identity and sufficient observations can verify the threshold. An unavailable or incomplete observation remains inconclusive. Use this adapter when a deployment has an Argo AnalysisRun.

## Pinned evals and evidence-backed publication

`factory benchmark --frozen evals/frozen.json` validates a six-issue manifest. Three cases use the Codex issue grader and three use exact upstream acceptance replays. Use the existing independent runners for the appropriate case class. For paired comparisons pass `--trials results.json` with `round`, `case`, `variant`, `verified`, `seconds`, `tokens` and `interventions`. Use `baseline` and `candidate` as variants. You can select an exact cohort using repeated `--case`. Promotion needs two complete paired rounds, preserved quality, and replicated efficiency gains.

The main-owned trusted judge emits a manifest with the contract, artifact,
exact candidate and policy revision. A separate Actions job attests it. Local
`factory publish MANIFEST --candidate SHA --contract named-greeting` is a
read-only preview. To publish, dispatch the trusted workflow from main with the
exact candidate and approved contract, and set `publish=true`.

The final job runs reviewed main code with a repository-scoped Actions token.
It records a staging action in the SQLite ledger, reserves a create-only
`factory/intent-<sha>` ref, then creates and reads back
`factory/verified-<sha>`. The remote reservation and staging refs survive failed
runners. A rerun checks signed evidence again and reuses matching refs. The job
uploads its ledger and receipt. The stage never executes candidate code. The
upstream PR ledger retains its own follow-up rules.
[GitHub attestation verification](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations#verifying-artifact-attestations-with-the-github-cli)

## Record runs and find repeated failures

`factory record-run SPEC --runs .adl/factory-runs` indexes one immutable run.
Provide a stable `id`, full `head` and `factory_revision`, and timezone-aware
`finished_at`. Add `pr` for an upstream PR and `base` when recording a Codex
recipe's starting point. In `receipts`, map the available kinds to approved local
paths, relative to the spec. Kinds include `workflow`, `recipe`, `readiness`,
`runtime`, `pr`, `browser`, and `assessment`. `trace` optionally names a raw
Codex log that stays local. The index stores its digest. `metrics` may contain
wall seconds, tokens, USD cost, and human interventions under
`wall_seconds`, `tokens`, `cost_usd`, and `human_interventions`. Omit unmeasured
values.

An assessment binds `head` and `dimensions`. Each dimension records `state`
(`passed`, `failed`, or `unknown`), a stable `reason` key and an `evidence`
reference. Use `skill_adherence`, `test_redundancy`, and `retry_efficiency` for
reviewed assessments. Use observed evidence to distinguish a missing required skill
from an unavailable transcript. An assessment supplies diagnostic evidence. It
cannot turn failed acceptance checks into a verified run.

```sh
python3 -m delivery factory --output .adl/upstream-ci/portfolio.json portfolio \
  .adl/upstream-ci/current.json .adl/upstream-ci/actions.json --runs .adl/factory-runs
python3 -m delivery factory --output .adl/factory-improvements.json mine-runs --runs .adl/factory-runs
```

The portfolio includes the indexed receipts for the exact PR head. The miner needs
two distinct runs with the same factory cause before emitting a stable proposal.
Runner outages do not count as factory defects. Start from the linked evidence and
reproduce against the old factory revision. Test the same behavior against the
proposed revision and preserve a held-out normal case. Keep the resulting factory
PR and later observation separate from the original application PR.

For UI changes, set `readiness.browser_required` in the reviewed upstream
contract and pass `--browser-proof PATH/browser.json` to `upstream-prepare`.
It checks both revisions, all four scenario outcomes, and the screenshot digests.
The preparation gate packages the artifacts alongside the generated PR body.
Upload the bundle to the PR's approved evidence destination.

Set `--runs .adl/factory-runs --pr PR_URL` on `upstream-prepare` to index the
readiness and browser receipts as part of verification. For other producers,
drop reviewed specifications in a private spool and pass `--spool DIR` to
`mine-runs`. A repeated scan retains each immutable run once.

## Replay a factory change and observe release events
```sh
python3 -m delivery factory --output .adl/replay.json replay-change \
  --baseline OLD_SHA --candidate FIXED_SHA \
  --contract contracts/factory/workflow-identity.json --logs .adl/replay-logs
python3 -m delivery factory lifecycle \
  --repository OWNER/REPO --environment hosted-staging
```

The replay executes a reviewed, digest-pinned driver against two detached factory
checkouts. It requires both a reproduced incident and a held-out control. Each
receipt lists the actual exit, behavior marker, elapsed time and log digest.
The frozen benchmark includes two factory incidents, HEAD drift and the
missing readiness index. Each has its own held-out normal workflow. Use
`replay-change --frozen evals/frozen.json --case workflow-identity` or
`--case readiness-index` with an explicit candidate and log directory. Hosted
delivery runs both pinned incident suites and saves their evidence. This cohort
is separate from the six existing issue tasks used for Codex comparisons.

Lifecycle reads recent GitHub deployments and published release tags. Use
`--reverts FIRST LAST` to include first-parent Git revert messages from an exact
range. Mutable tags report their current resolution. A deployment status is
provider metadata and leaves runtime verification inconclusive. Revert messages
are historical declarations.

For a live Argo observation, use the existing `factory analysis` arguments for
the contract, candidate revision, deployment and UID, and supply
`--context CONTEXT --namespace NAMESPACE --name RUN` in place of a file. The
command performs one read through the configured kubeconfig. Use a read-only
Kubernetes identity and a reviewed runtime contract.

Use `factory measure-runs --runs .adl/factory-runs` to compare factory versions
on distinct verified changes, median wall time and known observation coverage.
Per-verified-change metrics include unsuccessful attempts in the numerator and
remain blank when a run is missing that metric. Read these reports alongside
the fixed-cohort benchmark before adopting a change. Use actual billed data
when putting USD amounts into a run spec.

For a task-specific routing comparison, add `--cost-routing` to the frozen
benchmark with a selected cohort and billed `cost_usd` for each trial. The
baseline remains the recommended route while data is incomplete, independent
verification fails, or two paired rounds do not each clear the cost gate
without regressions in latency or interventions. The report is advisory.

`factory assess-process FACTS.json` converts reviewed observations into the
assessment rubric. The source ties to a full `head` and an `evidence` reference.
An optional `skills` record declares `complete`, `required`, and `loaded`.
An optional `tests` record declares `reviewed` and a list of confirmed
`redundant` tests. An optional `retries` record declares `complete` and
`repeated_without_change`. Facts can also enter a run directly as the
`process` receipt. Unobserved dimensions remain unknown.

## Bind run provenance and report outcomes

`factory definition --revision SHA` emits the committed factory files and
Git object IDs for an exact policy revision. `upstream-prepare --runs DIR`
records that snapshot, the base and candidate, and the exact patch digest.
Other producers can supply a `definition` receipt and a local `patch` path in
the run spec. Definition receipts are checked against the committed policy.
Old immutable records continue to load with their original coverage.

`factory outcome-report --runs DIR --ci CI.json --lifecycle LIFECYCLE.json
--production-environment NAME` joins upstream merges to readiness proof for the
submitted head and an independently established merge baseline. Use
`--resolve-merge-bases` with authenticated GitHub access to recover the first
parent of an ordinary merge whose second parent matches the submitted head.
A current base ref, squash merge or rebase merge does not establish that
baseline. The report uses matching evidence recorded by merge time. The GitHub
merge commit remains a separate identity. An optional
`--observations FILE` supplies an array of trusted impact verdicts from
`factory analysis`. An owned production outcome requires the designated
environment, a successful deployment, a matching deployment ID and revision,
and a threshold observation after deployment creation. Staging and missing
analysis evidence do not establish production success. Metric totals stay
unknown if any indexed attempt in that outcome is missing the measurement.

## Local operator console

Start the console from the factory checkout containing your private evidence.

```sh
python3 -m delivery.console --root "$PWD" --port 8765
```

Open `http://127.0.0.1:8765/`. The overview reads the local upstream board and run index. Use the queue to filter PRs, inspect their current recorded checks and follow the links to GitHub. Refresh rereads local evidence after a 30-second cache window. The campaign monitor publishes `queue-live-board.json` independently of the console. The console selects the freshest valid snapshot and can fall back to earlier local receipts. A timestamp with zero PRs indicates an empty board. An unavailable board has no timestamp.

Runs & traces shows indexed receipts and recognized local Codex transcript layouts. Session details display bounded events. Choose **Show recorded agent messages** to inspect message excerpts. The viewer omits command and tool-output fields. Message excerpts may contain private context quoted by an agent. Judge scores, improvement experiments, benchmark cohorts and usage come from available factory evidence. Benchmark selections are browser-local. Billed USD requires an actual billing measurement. This console serves one operator on loopback and provides read-only access to the factory.

### Approve the exact prepared draft

The issue-run command keeps the existing spec approval and separate local
candidate verification. After the candidate is verified, it returns
`waiting_for_publication_approval` with `draft.md` and a publication intent
binding the repository, branch, base, candidate, title and body digest.
The operator reviews the intent and draft, then supplies a local approval file
containing `{"operator": "YOUR_GITHUB_LOGIN", "intent": PUBLISHED_INTENT_OBJECT}`
using `--publication-approval FILE`. Keep the approval file under operator
control. Both the CLI and Python issue runner require the approval. The
runner rechecks the live issue and rejects a changed intent. It also checks
the fetched draft's title and body before recording publication, including
when resuming an earlier attempt.
This approval covers opening that exact owned draft. Merge and deployment
have their own approval decisions.
