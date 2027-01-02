# Keep the CLI worker supplied alongside the native team

Use this default queue from the canonical checkout after claiming the campaign.
Keep the existing [owner and helper limits](autonomous-campaign.md#on-demand-worker).
Use one CLI lane alongside the [native team](../.agents/skills/adl/references/team.md). Reconcile prior work and stop an older consumer before switching.

## Local setup

After claiming, use the owner thread UUID as `$owner`. With ADL_RUN_ID
privately exported in the authorized worker environment, run this once in
a visible terminal from the same checkout.

```sh
python3 -B -u -m delivery.pace.session --owner "$owner"
```

The command checks existing ownership, preserves prior owners, supervisor
IDs, credit start and repair receipts, and starts the lane and local reporter.
It cannot claim or resume a campaign. Use `--register-only` for setup alone.
Never pass the run ID on a command line. Confirm both processes and check
that pace.json advances. Do not launch a second reporter or lane.

## Prepare the next patch

Run `python3 -B -m delivery.pace.flow next` for the shortlist and recent outputs.
The owner’s intake command with `--queue` also stores a private shortlist for
the [native team](../.agents/skills/adl/references/team.md). It samples the latest
ten open issues per eligible repo and three recent comments per issue. The
native team checks the claim and freshness before reuse. Its standby work
is advisory and separate from CLI ready jobs. CLI idle time excludes native
agent activity.

An idle lane can fill its three ready slots with four fresh items per comparison.
Intake checks the ten latest open issues per eligible repo for changes, skips
assigned issues, linked closing PRs and recent open same-repository PR references.
A report can have older references, so check the full timeline before building. Verify
other linked work and any restrictions on who may contribute yourself.
A matching evidence version reuses the prior screen in `pace/jobs`. A screen gives
advice only. Verify live ownership, discussion, duplicates, contribution policy,
checkout origin, disk, base and permission before implementation. Do not change
an item's gates to make it eligible.

Once you have an independent qualified proposal, implementation item or eligible
repair in another repo, dispatch immediately from the claimed owner shell.

```sh
python3 -B -m delivery.pace.flow patch --primary "$owner_repo" --item "$item" \
  --repo "$checkout" --base "$sha" --allow "$source" --allow "$test" < "$brief_file"
```

Supply the exact failing behavior, controls and offline test command in the brief.
The existing queue retains the job while busy, gives ready patches priority and
checks the evidence version before and after isolated work. Keep the source
checkout until completion. Inspect and verify the returned patch before use.
No worker can publish. If blocked, record the specific missing check and move on.
Use the existing Astra design or review route only for a concrete unresolved
design decision or high-impact correctness risk after focused Sol verification.
Use the shared slot when free and include the evidence in the question.

Submit fresh independent work from the owner with
`python3 -B -m delivery.pace.batch submit < private-batch.json`.
The input is an array of one to three objects. Each has a unique lower-case
`name` using letters, digits, underscores or hyphens, a text `packet`, and
`args` containing either `["investigate"]` or the argument list starting with
`worker` from the operator guide. Use absolute checkout and output paths.
Ready patches take priority over investigations. Use lexical priority within
each class. Launch the first useful packet without waiting for a full batch.

Use `python3 -B -m delivery.pace.batch reserve < private-reserve.json` to
preapprove up to three more independent read-only investigations. The lane
promotes reserve jobs into free ready slots when it takes a job. Both queues
are limited to three each. Reserve never accepts patch commands. A failure or
stale claim stops dispatch. Check `refill_due`, `ready` and `reserve` before
a long operation and after context recovery. The local wait command also
wakes as a supplied queue drains to one waiting job.

Queue only independent jobs with current evidence. Refill before long builds
when useful work exists. Review each .out against fresh evidence. Reconcile
.failed and .running files before restarting. Archive stale packets outside
jobs when ownership changes. The lane rejects packets from an earlier claim.
Follow the normal pause procedure and verify shutdown.

## Publication and reporting

Run `python3 -B -m delivery.pace.batch check CHECKOUT PUBLISHED_SHA CANDIDATE_SHA`
with full hashes to detect workflow changes including incoming merge changes.
Check uncommitted files, fork access, workflow permission and project rules
independently. Hold blocked work before long builds.

After testing and confirming the published revision, append one JSON object
per line to verified-repairs.jsonl with `url` (GitHub pull request), `head`
(full SHA), `verified` (ISO time with offset) and `proof` (test and publication
receipt reference). The meter trusts these owner attestations and deduplicates
by URL and revision.

Run `python3 -B -m delivery.pace.meter --save` after passes to record
metrics.json and history.jsonl. This adapter uses the local Codex state_5
SQLite index and rollout files, zstd for compressed logs and the model rate
estimates in meter.py. Verify rates before interpreting estimated credits.
Missing usage or an immature cohort limits cost and merge comparisons.

The session’s built-in reporter records rolling 5, 15 and 30 minute
windows in pace.json, with change records and 15-minute summaries in
pace-history.jsonl. Use `python3 -B -m delivery.pace.pace 900` to wait for
pass, scan, failure or control changes between summaries. Both use local
files only. New receipts use job names. Older receipts are paired with serial output
boundaries, excluding ambiguous matches. Utilization starts at the current
claim while credit accounting retains the configured measurement window.
When the queue stays empty over a minute, check for eligible work and record
any real blocker. Avoid filling the slot with repeated analysis.

When `flow next` or `flow team` returns no work, read `next_wake` and `skipped`.
Counts cover the review list, options outside review, and for team planning
the leads examined before filling slots. A reviewed lead becomes eligible
again when its issue changes. Both lanes check recent comments for claims
before screening. Verify ownership live before starting work.


## One heavy command at a time

From the claimed canonical checkout, run builds, dependency installs, indexing,
lint, benchmarks and test suites through the shared lock. For example,

```sh
python3 -B -m delivery.resources --cwd "$checkout" -- go test ./...
```

Use one foreground command per invocation. Do not background children or
override the parallelism limits. The patch worker takes the same lock for its
isolated checkout and tests. Give native agents source-only work and run their
heavy checks through the owner. Unwrapped shells are outside this protection.
Continue lightweight triage and review while the lock is busy.

Review eligible owned scratch before starting below 25 GiB free. The guard
blocks below 15 GiB and stops owned commands crossing that floor. On macOS a
memory warning defers new work and critical pressure interrupts it. Other
systems use disk and concurrency limits only. Keep logs outside the checkout.
A cancelled run is incomplete even if some tests passed.

Check campaign status before dispatch or recovery. Inspect health problems,
pending intent, actual processes, logs and outstanding receipts. A running
receipt without the lock means uncertain output. After verifying no surviving
children, reconcile the local interruption under a valid claim with
`python3 -B -m delivery.resources --reviewed "what was checked and preserved"`.
This only acknowledges local build state. Reconcile public actions separately.
