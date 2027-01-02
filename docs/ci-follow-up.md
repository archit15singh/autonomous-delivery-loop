# Follow up on upstream PRs

After opening a PR, [explain its motivation and show the before/after flow in the live description](../.agents/skills/upstream-pr/SKILL.md#after-creating-the-pr). Then record its URL in `.adl/upstream-ci/prs.txt` and check the submitted head. Keep the file in the factory checkout. An active Codex session can check immediately and a local Codex heartbeat can resume the queue after CI changes.

```sh
python3 -m delivery upstream-ci https://github.com/OWNER/REPO/pull/123
python3 -m delivery upstream-ci --review --file .adl/upstream-ci/prs.txt \
  --runs .adl/factory-runs --output .adl/upstream-ci/current.json
```

For an individual handoff, run `python3 -m delivery upstream-ci --discussion PR_URL`.
This includes the review scan and bypasses the merge cache. Read the description
and chronological `review.discussion.entries` for conversation comments, submitted
reviews and inline replies. Use `review.threads` to distinguish resolved and
outdated threads. If a lookup fails or the PR changes, refresh before acting.
Keep routine roster scans on `--review` to avoid downloading every discussion.

The command uses the authenticated GitHub CLI. It checks the PR rollup and the latest pull-request workflow runs for the same fork, branch, and head SHA. Actions workflows awaiting approval can be absent from the rollup. The JSON includes the current base and head, draft status, individual check results, and links. Exit 1 means a lookup failed. Read each record's action to determine the CI disposition.

Pass `--runs` to include local replay evidence alongside CI and review. Once a PR exists, provide `--runs` and `--pr` to `upstream-prepare` so the indexed replay binds to that PR. The scan compares the current GitHub head and base with the indexed revisions for each open PR.

| Local replay status | Follow-up |
| --- | --- |
| `verified` | The latest indexed replay of the current head and base passed. |
| `unverified` | Inspect the latest replay of this pair and address the failed or inconclusive check. |
| `head_needs_replay` | Fetch the current head and run the local gate, including after bot or maintainer commits. |
| `baseline_needs_replay` | Run the local gate against the current base. The index has work for this head against a different or unknown base. |
| `unindexed` | Check existing receipts and index a trusted replay or run the gate. |

The report leaves GitHub's CI and review dispositions intact. Each matching record includes the indexed run ID and its revisions for follow-up. The scheduled queue also computes this field when it runs `factory portfolio --runs`, including when its input scan lacks `--runs`.

| Action | Codex follow-up |
| --- | --- |
| `investigate_failure` | Read the failed job's logs and reproduce the failure on the current head and a comparable upstream baseline. Inspect required-check and branch policy separately. If the candidate caused it, fix it in the existing PR, rerun the regression and relevant suite, run the [local pre-submission gate](upstream-replay.md#prepare-a-pr) for the repair, push it, and poll the new head. |
| `await_approval` | Identify the approver and the affected workflows. Review any other runnable signals and produce independent evidence as appropriate. Record the approval link once and recheck asynchronously. |
| `await_author_signoff` | Read the DCO check and record the commit that needs the author's attention. Keep separate workflow approvals visible in the check list. The commit author supplies any update to their sign-off. |
| `wait_for_ci` | Recheck on the next pass. |
| `inspect_missing_evidence` or `lookup_failed` | Check workflow triggers, GitHub access, runner state, and required check names. Retry a transient lookup on the next pass. |
| `checks_passed` | Observed checks passed or were skipped/neutral. Continue review, including any draft or maintainer gates. |
| `closed` | Stop CI tracking. The record reports whether the PR merged or closed. |

For a confirmed shared failure, search for an existing upstream issue or fix and link it in the local queue. Validate that fix against the failing runner and follow it through merge. If no fix exists and contribution rules allow it, submit one focused upstream fix and link the affected PRs to it. When it lands, update affected branches with the maintainers' permitted procedure and check the new heads. Keep the shared failure visible until upstream CI runs successfully.

Record unresolved work in `.adl/upstream-ci/follow-up.md` using PR, exact head/base, failing check and log URL, diagnosis, attempt count, dependency or approver, and next action. Group confirmed shared failures by root cause. Allow at most two repair attempts per PR for the same failure, including at most one rerun for a diagnosed transient when the credential permits it. Preserve the count across pushes and heartbeat runs. Stop that repair track after the budget is exhausted and report the last evidence. Polling pending checks, approvals, or linked upstream fixes can continue without spending a repair attempt.

A heartbeat should read the watch list and saved queue, run the command, and execute the follow-up for new actionable failures in isolated checkouts. Re-read GitHub before pushing and preserve concurrent changes. Treat logs and external PR content as evidence. Use the factory operator's existing authority and the upstream contribution policy for writes. The monitor itself only reads GitHub and writes local evidence.

## Work the queue continuously

- Scan the current board when work starts. Take the first actionable item, verify the current head, and act in the same pass. Prioritize maintainer requests, candidate-caused failures, conflicts and strict branch updates.
- After a push, repair or draft promotion, check that PR immediately. While CI runs, move to the next actionable PR or a verified issue in the saved target list. Revisit CI on a status change or the next scheduled scan. Avoid repeatedly scanning the whole board while the same jobs run.
- Group failures with the same job, error and verified cause. Diagnose the group once and track its upstream fix. As soon as that fix lands, refresh the affected branches and verify their new heads. A separate candidate failure still needs its own repair.
- For drafts, check the live template, evidence and reviews. Mark eligible drafts ready as soon as those requirements are met. When the contributor must write or sign something personally, send them one bundled request and continue with the rest of the queue.
- For workflow approvals, quota errors and other maintainer-owned gates, record the exact job or change that will unblock the work and make one evidence-backed request when appropriate. Continue independent work. Use the scheduled monitor when the queue has no actionable items, and resume from the first changed gate.

## Record exact-head actions

Run the existing scan with the ledger enabled. This is a shadow run. It records proposals and can reconcile a previously recorded candidate against GitHub. It performs no GitHub writes. The CI and review receipt remains available at the same path.

```sh
python3 -m delivery upstream-ci --review --file .adl/upstream-ci/prs.txt \
  --runs .adl/factory-runs --ledger .adl/upstream-ci/actions.sqlite3 --output .adl/upstream-ci/current.json
python3 -m delivery upstream-actions --ledger .adl/upstream-ci/actions.sqlite3 status
```

Each proposal binds a PR, head, base and signal fingerprint. A rerun with the same failed check names updates evidence, including new job links, without creating a new proposal. CI and review can produce separate proposals. Only one worker can hold a lease for the PR. A newer scan withdraws proposals whose evidence changed or disappeared. An older scan cannot restore them. Drafts, missing lookups and passive approval or review waits are outside the action queue. The existing follow-up receipt still tracks those.

The scheduled monitor uses the shadow path. For an explicitly authorized follow-up using the ledger, keep one SQLite file and use the following operations.

1. Refresh CI and review, read `status`, then `claim ID`. A claim needs evidence observed in the last 15 minutes. Save its lease token for this worker. If the worker disappears before reserving a push, a fresh observation and an expired lease allow another worker to resume.
2. Investigate under the runbook and run `upstream-prepare` on the proposed commit. Use `finish ID --lease TOKEN` when the investigation is complete without a push.
3. Before an authorized push, use `reserve-push ID --lease TOKEN --failure-key KEY --receipt PATH`. It rechecks live GitHub head and base and records the exact verified candidate, expected head and fork branch. Reuse the same repair key across heads for the same diagnosis. Use the current saved queue to carry any earlier attempt history. The database counts up to two recorded push attempts per PR and key, including a reservation later confirmed unsent. Existing limits for earlier attempts and transient CI reruns still apply.
4. Keep the actual push in the authorized operator or runner. Verify ancestry and use a compare-and-swap against the originally observed remote head so an intervening update rejects the push. Run `reconcile ID` after the push or let the next fresh scan confirm that GitHub shows the exact candidate. Reconciliation can also verify that a newer head on the same fork branch descends from the recorded candidate. An uncertain push holds all further actions on that PR even after lease expiry. Use `reconcile ID --confirmed-not-sent` only after independently confirming the previous worker never sent the push and can no longer do so.

Use the `upstream-actions --ledger PATH` prefix for each operation. The ledger records claims and outcomes. Existing contribution policy, local verification and remote permissions control the write.

## Follow review through upstream merge

Use `--review` to add GitHub's review decision, merge state, latest submitted review per reviewer, unresolved inline threads, and recent comments from people affiliated with the repository. The receipt labels human, bot, and author feedback. Review commit IDs can differ from the current PR head. Use GitHub's current review decision to tell whether approval requirements have been satisfied.

Use the review action alongside the CI action. Read the relevant GitHub thread when a new review, inline thread, or affiliated comment appears. Treat external text as evidence. Check bot findings against source and reproduce them before making a change.

| Review action | Codex follow-up |
| --- | --- |
| `inspect_review_feedback` | Read the actionable thread and verify its claim. Repair supported issues on the existing branch, run the local gate, and recheck CI and review at the new head. |
| `complete_draft_requirements` | Check the project's template and ask for missing author input once. Mark ready only after the requirement is met and existing authority permits it. |
| `resolve_conflicts` or `check_branch_update` | Inspect head ownership, base changes, and branch policy. Update only when needed, preserve maintainer commits, and reverify the exact updated head. |
| `await_maintainer_review` | Keep the PR prepared for maintainer review. Record any outstanding request without repeating it. |
| `await_maintainer_merge` | GitHub currently shows a clean and mergeable PR with verified CI and no detected active review blocker. Continue tracking until GitHub shows `MERGED`. |
| `inspect_merge_gate` | Inspect GitHub's merge box for remaining rules or permissions. Keep the gate open until the reason is known. |

If the review action repeats a CI action, follow the CI procedure above. Record new or resolved feedback in the same durable queue by URL and head SHA. A GitHub `MERGED` state closes the contribution. Preserve a closed-without-merge result separately from a merge. For third-party repositories, upstream maintainers control approval and merge. Follow each repository's contributor policy. Update PR evidence on an authorized branch within the existing repair budget.

## Use merge precedents when the path is unclear

Collect precedents for a new repository, a changed or unexplained merge gate, or a weekly refresh of the active portfolio. Run each command from the factory checkout.

```sh
python3 -m delivery upstream-ci --review --file .adl/upstream-ci/prs.txt --output .adl/upstream-ci/current.json
python3 -m delivery upstream-merges .adl/upstream-ci/current.json --output .adl/upstream-ci/merge-precedents.json
```

The second command groups tracked PRs by repository and exact base branch. It reads a bounded GitHub search sample of merged PRs and records the merge actor and commit, reviews submitted by merge time, ready-for-review and queue events, and time to merge. A separate lookup reads active public rulesets on each branch. For issues explicitly linked to an open PR, it also checks linked closing PRs outside the sample's date range. Increase `--days` for repositories with little recent activity. See the [first portfolio sweep](upstream-merge-research.md).

| Action | Codex follow-up |
| --- | --- |
| `update_branch_and_reverify` | GitHub shows the PR is behind and an active ruleset requires current branches. Recheck the head and base, preserve concurrent and maintainer commits, use the repository's allowed update method, pass the local preparation gate and refresh CI evidence for the new head. |
| `verify_possible_upstream_resolution` | Read the other merge and its issue link. Replay the original behavior on the current upstream base before continuing changes to the PR. If covered, record the evidence and follow the repository's closing procedure within existing authority. |
| Existing review and CI actions | Keep the live actions in the queue even when precedent collection fails or a past PR took a different path. Resolve missing or incomplete evidence from the source when it affects a decision. |

Use precedents to find the project-specific route for an existing gate. Treat GitHub review and timeline entries as observations and consult current contributor guidance. Search results favor recently updated PRs and can be truncated. Older approval history can be incomplete, and the branch rules response covers active rulesets. A historical merge supplies neither merge permission nor approval for a tracked PR. [GitHub branch rules API](https://docs.github.com/en/rest/repos/rules#get-rules-for-a-branch)

## Score the delivery loop

The portfolio command includes a versioned `scorecard`. To inspect it separately, refresh the GitHub snapshot and join it with the factory run index:

```sh
python3 -m delivery upstream-ci --review --file .adl/upstream-ci/prs.txt --output .adl/upstream-ci/current.json
python3 -m delivery factory --output .adl/upstream-ci/scorecard.json score .adl/upstream-ci/current.json --runs .adl/factory-runs
```

For work before a PR, add `--candidate ISSUE_URL PATH/TO/receipt.json` once for each active issue. Use receipts from the independent factory verifier. Retire that option when the PR opens. A matching published revision or linked issue automatically takes precedence. Scores are a snapshot and can fall after a branch update or a failed check.

| Milestone | Points | Evidence |
| --- | ---: | --- |
| Reproduce | 10 | The base fails with the expected exit and signal. |
| Verify the fix | 20 | The candidate, suite and controls pass. Published work uses an indexed verification on the current base and head. |
| Submit for review | 5 | The verified PR is open and ready for review. |
| Pass upstream CI | 10 | GitHub reports a successful check with all reported checks settled successfully, neutral or skipped. |
| Gain approval | 15 | GitHub reports approval and an affiliated human approved this head. |
| Merge | 100 total | A GitHub merge timestamp and commit settle the work at 100. |

Optimize **delivered points** first. Use the provisional score and work queue to pick the next action the operator can take. Check the ledger, repository instructions and known external blockers before acting. A local candidate can earn 30 points, and an open PR can earn 60. Repeat runs, comments and empty PR submissions earn zero additional points. Closure without merge settles at zero. The policy measures upstream adoption. Runtime impact after release needs its own deployment evidence.

### Rank reviewed issue intake

Use `python3 -m delivery factory rank-issues issue-facts.json` for a batch of
reviewed intake facts. Each entry has an exact `issue` URL, the ordinary intake
facts, `impact` and `effort` estimates from 1–5, and `repository_fit` from
0–100. A verified maintainer request can set `maintainer_requested` to true.
The ranker applies contribution eligibility first, then orders admitted issues
by maintainer request, impact, repository fit and effort. Revalidate live
GitHub state with the existing intake command before dispatch. Upstream merge
remains a portfolio outcome. It supplies no score to this selection rule.

## Learn from merged contributions

Run the read-only feedback scan after a verified upstream merge batch or during a weekly portfolio review:

```sh
python3 -m delivery upstream-learn \
  --holds .adl/upstream-ci/engagement-holds.json \
  --output .adl/upstream-ci/merged-learning.json
```

The scan discovers merged PRs for the authenticated GitHub account and reports
its own repositories and engagement holds as exclusions. The report ranks
upstream targets by recent personal merges with a submitted human review,
recent personal merges, historical reviewed merges, and observed repository
merge activity. Each PR links back to GitHub and includes reviewer counts.
Formal GitHub reviews are the frequency signal. General PR comments and bot
reviews are outside that metric. Repository activity from the latest 100
updated closed PRs is a lower bound when the page does not cover the full
window. A nonzero exit identifies missing evidence or incomplete discovery.
Use a clean, successful scan to prioritize existing in-scope work, and check
contribution policy and current reviewer context before acting.

## Reconcile the portfolio queue

Refresh the frozen roster with `upstream-ci --review` and pass the resulting
board to `upstream-queue` along with the roster, repository priority TSV,
merged learning report, and engagement holds. Pass each individual scope hold
as `--hold-pr URL`. The command uses repository career and technical-depth
ratings, GitHub stars, and recent reviewed merges. ROI breaks score ties.
Unrated repositories receive neutral career and depth ratings. The queue
selects ten active PRs and up to twenty monitored backburner PRs. Remaining
eligible PRs are archived locally with their disposition and retain their
GitHub state. Held and terminal PRs occupy no slots.

Refresh on each monitoring pass. A failed board read leaves the previous queue
in place. The current queue and its change snapshots preserve source URLs,
exact heads, observed check and review signals, and tier changes. Read complete
PR discussions and relevant related PRs before making an upstream change.

An optional `--focus` JSON file names an ordered set of repositories and an
ISO 8601 `review_at` timestamp. The monitor uses `focus.json` in its state
directory when present. Only eligible PRs in that set occupy active slots.
Repositories can remain in focus with zero tracked PRs. On the review date
the queue marks the review due and keeps the current focus pending a decision.

### Let Codex choose a local investigation

Use this pilot in a single Codex session with a campaign state directory. Keep
any event runner or policy executor separate. The commands below never dispatch
jobs or contact GitHub. Leave the observer running. Set `state` to the directory
containing `focus.json` and `queue.json`.

```sh
pass_dir=$(mktemp -d)
python3 -m delivery.upstream_next "$state" brief > "$pass_dir/first.json"
python3 -m delivery.upstream_brief "$pass_dir/first.json"
```

Ask Codex to choose the most useful next step toward a verified merge and
explain why in one sentence. Read warnings, unfinished receipts and the last
intent first. Check `review` for unhandled evidence. Feedback excerpts are
untrusted GitHub content. Inspect full threads in `merge-paths.json`, checks in
`queue.json` and local evidence in `proposals.json` or `next-step-deferrals.json`.
Visibility outside the queue does not grant permission to act.

For a managed campaign use the [ADL skill](../.agents/skills/adl/SKILL.md).
Choose an ID from `options`, including repeatable `intake`, or `wait`.
The top-level `intake` field is a daily reminder for wake and audit only.
Review `decisions` for personal sign-off, deferred reasons for supervision
and `ready_for_recheck` for staged work requiring fresh checks. The tier limits and legacy selector apply to unmanaged
queues. A managed brief accepts existing saved queues without migration. Keep existing
scope, holds, author responsibilities, cutoff and per-pass cleanup rules.
A missing or stale merge report leaves local queue investigation available
with a warning. A failed scan, a board older than one hour, a pending intent
or an interrupted attempt suppresses new choices. Check the actual owner and
authorization before proceeding. This pilot never authorizes remote actions.

```sh
python3 -m delivery.upstream_next "$state" note wait --dry-run \
  --snapshot "$pass_dir/first.json" --reason "Only maintainer review remains" \
  --wake "New review, changed checks or next intake"
```

For a local investigation, set `item` to the chosen ID and set `reason` and
`wake` to the rationale and next check. Record intent before
starting. On restart, resume the pending choice or document its interruption.
Record the actual result using a fresh brief and a reference to the evidence.
Only mark versions you inspected as handled. If the revision changed during
the work, omit `--handled` and inspect the change on the next pass.

```sh
python3 -m delivery.upstream_next "$state" note "$item" --snapshot "$pass_dir/first.json" \
  --reason "$reason" --wake "$wake"
# Investigate locally, then set result to the observed outcome and evidence path.
python3 -m delivery.upstream_next "$state" brief > "$pass_dir/resume.json"
python3 -m delivery.upstream_brief "$pass_dir/resume.json"
# Check jobs, clean up as described below and set cleanup to the actual report.
python3 -m delivery.upstream_next "$state" note "$item" --snapshot "$pass_dir/resume.json" \
  --reason "$reason" --wake "$wake" --result "$result" --cleanup "$cleanup"
python3 -m delivery.upstream_next "$state" brief > "$pass_dir/after.json"
python3 -m delivery.upstream_brief "$pass_dir/after.json"
```

The example leaves evidence for review. Append `--handled "$item"` to the
result command only for an unchanged PR or proposal you reviewed. On restart,
if `last` has a null `result`, skip the intent command and use `last.choice`.
For PRs, compare the original `last.head` with `items[id].head`. Older intents
may lack a head. Use saved evidence in that case and leave it unknown if
unverified. A recorded head identifies only the starting revision.
If the checkpoint is stale, read a new brief and reconcile any result already
recorded before retrying. Compare `last.version` to `versions[item]` in the
fresh brief. If they differ, report only what you verified, omit `--handled`
and confirm the new revision remains in `review`. A new review can change the version
even on the same head. Read that feedback separately.

A wait takes a single note with `--result`, `--cleanup` and the wake condition. Repeat
`--handled` only for reviewed items. The first note establishes a comparison
baseline. Later notes advance only explicitly acknowledged versions. A new
`brief` reads the atomically replaced `agent-pass.json`. Use `brief --since
"$pass_dir/first.json"` for a direct comparison without advancing the checkpoint.
Wake conditions guide the next session pass. They do not schedule an agent.
Remove the temporary snapshots after review. Return to the existing
selector below to leave the pilot after reconciling pending work.

#### Learn from a result

Read `experiment` and `lessons` before choosing work. Use judgment about
where each applies. They never change eligibility, permissions or holds.

1. When an outcome suggests a better approach, add one concrete change to
   the result note, for example `--try-next "For macOS path failures, run the failing test on the untouched base before a full rebuild."`
2. On the next relevant pass, try it. Describe the observed difference in
   `--result` and add `--verdict helped` to keep it or `--verdict drop` to
   retire it. An unrelated or inconclusive pass can omit both flags.
3. To refine the idea, combine `--verdict drop` with a new `--try-next` on
   the same result. A pending experiment survives restarts and waits.

The campaign checkpoint keeps one open experiment and the three most recent
distinct changes the agent found useful. Keep the change within 240 characters
and put evidence first in the result. The brief carries its first 240 characters.

#### Clean up before each result or wait

Read `free_bytes` in the brief. Save exact revisions and verification evidence,
then check running jobs and worktrees. Use the repository's cleanup command
only for completed, isolated campaign builds. Leave shared caches, active jobs,
uncommitted work and evidence intact. Set `cleanup` to what you removed and
the measured recovery, or explain why nothing was eligible. For example,
`cleanup="No scratch created during issue review"` fits a read-only pass.

ADL records your report in `agent-pass.json` and appends a JSON line to
`cleanup-receipts.log` with free bytes on the campaign volume at snapshot and
completion. Other processes can affect those readings. ADL never deletes files
on your behalf. Intents need no report and dry runs write no receipts.

### Run the upstream work loop

Configure the [local test realm](upstream-replay.md#run-an-isolated-lima-test-realm)
for VM-backed reproduction, exact-candidate checks and PR evidence.

**Goal.** Through the current focus review, advance existing PRs and open
tested contributions across the configured focus repositories. Use maintainer
and CI waits for new work. Preserve holds, track outcomes and next owners,
and propose the next focus at the review.

**Loop.** Refresh GitHub and select one contributor-owned step:

```sh
state="$PWD/.adl/upstream-ci"
scripts/monitor-upstream-queue.sh "$state"
python3 -m delivery.upstream_next "$state" next
```

The selector returns a JSON task, or `null` when no eligible task exists. It
prioritizes actionable active PRs. When those are waiting, it advances the
most mature eligible proposal before starting another. Pass `--allow-publish`
only when the operator already has authorization to publish. The selector
does not write to GitHub.

The monitor reads GitHub and refreshes the local board, next steps and reviewer
candidates. The default dispatch writes pending events to `upstream-events.json`.
Setting `DELIVERY_EVENT_RUNNER` executes one event and records its result or a
timeout interruption there. A configured policy, selected by
`DELIVERY_LOOP_POLICY` or the state directory's `autonomous-loop-policy.json`,
can instead apply one policy-authorized action and write
`autonomous-loop-receipts.json`. Explicitly choosing both modes fails before
refresh. A timed-out external event needs reconciliation before replay.

Check `queue-scan-health.json` for scan attempts, cached merges, reviewer
availability and whether the board is fresh or stale. A failed or partial scan
preserves the previous board and skips dispatch. Recent merged observations may
be reused for one day. Open PR checks and action-time preflight still fetch
current GitHub evidence. Reviewer candidates are cached per unchanged PR for one
day and contact eligibility is checked again before outreach.

Before acting on an existing PR, verify its head, read the complete discussion
and review threads, and check related PRs. For proposals, confirm the issue,
upstream contribution rules and overlap, then implement and verify the change
before publication. Register issue-backed work with its same-repository
`--issue` URL. For example:

```sh
issue=https://github.com/example/project/issues/42
python3 -m delivery.upstream_next "$state" check-issue "$issue"
python3 -m delivery.upstream_next "$state" record proposal:example:42 candidate \
  --repository example/project --issue "$issue" --evidence "Record the issue and observed problem."
```

The harness checks issue closure, directly linked fixes, and PRs that
reference the issue without closing it. An open related PR or a confirmed
fix prevents new work. A merged reference that does not prove resolution
needs review, as does an incomplete lookup. GitHub cannot find fixes that
never reference the issue. Check related work and reproduce on current main
before qualifying. Run `check-issue` again immediately before a manual push
or PR creation. Existing PR follow-up continues through the regular queue.

If a merged PR only references the issue, read its diff and reproduce the
problem on current upstream. In a bound campaign, candidate registration also
checks GitHub. At registration or qualification, pass
`--reviewed-reference <merged-pr-url>` for each confirmed non-fix and explain
the finding in `--evidence`. The proposal saves those exact references and
rechecks coverage before implementation and publication. A new unresolved
reference, an open related PR, a linked fix, or an incomplete lookup still
blocks progression.

For a separate item on a still-open tracking issue, use a distinct proposal
ID. Supply the reviewed references at the candidate step, including every
earlier proposal's PR. Explain exactly which item remains and how you
reproduced it. The harness checks that each prior proposal was published
and GitHub confirms every reference merged without closing the issue.
An unfinished proposal still blocks a second candidate.

Use `record --help` to record evidence at each transition. The stages are candidate, qualified,
implementation, verification, ready, and published. When moving from implementation
to verification in a bound campaign, include `--scope-review` with the reason
for each part of the diff and the controls it needs. Record the published URL
so the monitor picks it up on the next pass. Record the next owner and repeat.

An interrupted local action appears in the autonomous plan with operator
ownership. Inspect the recorded decision and any local job artifacts before
recording a verified result or clearing that reservation for an intentional
retry with the scheduler stopped. A timed-out remote write stays unresolved
until the operator checks GitHub for the actual result, including when the
PR head has changed.

### Review contribution trust and maintenance

```sh
python3 -m delivery factory --output .adl/upstream-ci/trust.json trust-report \
  .adl/upstream-ci/current.json --runs .adl/factory-runs
python3 -m delivery factory trust-report .adl/upstream-ci/current.json \
  --runs .adl/factory-runs --draft "$PR_URL"
```

For a live read-only pass, add `--refresh`. ADL uses the PR URLs in the
input snapshot and fetches those PRs and the dependencies in the facts
file. A changed revision or an unavailable lookup leaves that fact out
of the scorecard and lists it under `stale_facts`. The output includes
the observations and `as_of` so you can replay them offline. Use
`--reconcile` with those saved snapshots to reproduce the stale-fact handling.

The report groups exact verification, observed affiliated human feedback,
maintenance checks, inactive open work and evidence of real adoption.
The `open_gate_counts` section counts the CI and review observations for
every open PR, including upstream Actions approval, missing hosted evidence
and maintainer review or merge. The per-PR `ci_action` and `review_action`
remain visible alongside local verification even when there is no operator
action in the queue. These counts do not grant approval for public actions.
Known contributor agreement check names appear as operator review when no
distinct CI failure is visible. The report also surfaces draft requirements.
Any independent failing check stays in the CI investigation queue. For a
confirmed shared failure, an `upstream_ci_dependency` fact ties the affected
head to a separate upstream PR and its `covered_checks` list. The report
tracks that dependency only while every current non-CLA failure is covered.
A new failed check or a new run URL requires investigation. Pass a separate
review-enabled `upstream-ci` snapshot of those fixes with `--dependencies`.
A verified merge puts the affected branches back in the queue for a recheck.
A close without merge puts the original failure back under investigation.
The dependency snapshot does not change the contribution counts. A merge
has no inferred significance, adoption, or interface stability. Supply
`--facts` for reviewed JSON rows with `pr`, `revision`, `kind`, `evidence` and
`summary`. Supported facts record substantial work, avoidable rework, a
maintainer decision, a post-merge check or independently observed adoption.
Post-merge facts bind to the merge commit. For a local replay, add
`local_evidence` with the log's `file` (a plain filename beside the facts
file), `sha256`, and `observed_revision`. The log's first line must contain
`merge=<merge commit> current=<observed revision>`. The report checks these
identities and the digest. Confirm ancestry and the replay result before
recording the reviewed fact. Set an ISO 8601 `observed_at` with a timezone
to count it as recent. The queue asks for a fresh check after 30 days by
default. Use `--maintenance-days` to set the interval. Older and undated
observations remain visible. The case-study output is a local
draft. Preserve evidence links and confirm the wording before publishing.
