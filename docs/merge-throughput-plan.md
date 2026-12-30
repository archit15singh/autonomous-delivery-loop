# Increase verified upstream merges

Proposed implementation plan for the [campaign loop](autonomous-campaign.md). No change to live authority, scheduler or repository scope. Start from the current working tree, including the handoff and merge-path work. Keep campaign data local under `.adl/`.

## Outcome and baseline

Optimize for distinct, meaningful upstream PRs confirmed merged by GitHub per seven days. Count each repository and PR number once using the merge timestamp and commit. Report reversions separately. Exclude self-merges into forks, duplicate work and artificial PR splitting. Track the user-facing improvement or maintainer request each patch addresses.

The December 12–19 cohort had 19 openings. On December 21, one had merged, one had closed unmerged and 17 remained open. The wider portfolio had 42 open PRs, 34 in three repositories. All ten active slots went to a single repository. Of 12 ready proposals, three were held, three already had a fix or competing PR and six passed only the initial coverage check. The observer was live, but the brief offered one runnable investigation.

Use ten meaningful merges a week as a stretch goal. Review progress weekly. Compare like-aged submission cohorts at days 7, 14 and 30, including open submissions in the denominator and reporting them separately. Keep calendar-week merges distinct from cohort conversion. A short pilot can establish faster handling, while merge outcomes need mature cohorts.

## Build order

| Delivery | Dependency | Independently verifiable result |
| --- | --- | --- |
| 0. Baseline and replay | None | A reproducible read-only comparison |
| 1A. Ranking and review | 0 | Every eligible PR has a next action |
| 1B. Discovery and readiness | 0 | A fresh queue of uncovered issues |
| 1C. Parallel execution | 0 | Workers can safely advance different tasks |
| 2. Publication and handoff | 1A–C | Verified results reach GitHub once under approved policy |
| 3. Rollout and learning | 2 | Faster response and measured merge outcomes |

Develop 1A, 1B and 1C concurrently in isolated worktrees. Agree on task identity and observation fields in phase 0. Assign shared brief and selector integration to one owner. Ship visibility and ranking first, even if publication decisions remain open.

## 0. Establish a replayable baseline

- Extend [learning](../delivery/upstream_learning.py) and [cutoff reconciliation](../delivery/upstream_cutoff.py) to record observed time, issue, PR, head, base, contributor relationship, action, next owner, review and merge timestamps. Derive these from existing receipts and history.
- Measure time from discovery to qualification, green checks to authorized publication, actionable feedback to response, and first review to merge. Separate approval waits, CI waits, failed lookups and missing timestamps.
- Replay frozen snapshots privately in disposable state. Use synthetic cases in version control. Compare old and proposed decisions using only facts available at the time. Keep raw campaign data and private comments out of fixtures.
- **Exit test** — Reconcile all 42 open URLs and the 19-submission cohort on the frozen snapshot. Repeated scans cannot inflate counts. Incomplete pages produce unknown values. Run the existing campaign, queue, monitor and handoff tests.

## 1A. Route work by the next useful action

- Change [queue ranking](../delivery/upstream_queue.py), [selection](../delivery/upstream_next.py) and [merge paths](../delivery/upstream_merge_paths.py). Keep repository membership and explicit holds as gates. Remove list order as a ranking override and remove the 10/20 cutoff from eligibility. Retain small display pages.
- Reserve capacity for new human feedback, requested changes, contributor-caused failures and required branch updates across the whole portfolio. Compare failures against the exact base and matrix. A behind branch alone does not warrant a push.
- For new work, prefer confirmed demand, recent external reviews and merges, short response times, reproducible value and affordable verification. Use 30-day mature cohorts with a 90-day fallback. Display sample sizes and uncertainty. Separate bots and staff, treating uncertain affiliation as unknown. Use stars and career fit only as tie-breakers.
- Start by limiting new submissions to two outstanding unreviewed PRs per repository, subject to stricter project rules. Continue servicing all existing work. Trial exceptions for explicit maintainer invitations. Reserve one discovery slot for promising repositories with sparse data.
- **Exit test** — A fresh review request on PR 31 outranks passive waits. Reordering the focus list has no effect. A held PR stays held. A saturated repository still receives repairs. Replay the behind-base case and require a live branch-rule check.

## 1B. Keep discovery and verified work fresh

- Update [events](../delivery/upstream_events.py), [brief](../delivery/upstream_brief.py), [issue coverage](../delivery/work_intake.py) and the [monitor](../scripts/monitor-upstream-queue.sh). Replace the daily intake token with per-repository update cursors and deduplicate by issue and revision.
- Poll changed issues every 15 minutes initially and active PR feedback every five minutes within API budgets. Use overlapping windows, pagination, backoff and periodic full reconciliation. Advance cursors only after complete scans. Keep the observer read-only.
- Check project acceptance rules, claims, timelines, closing references, related titles, diffs and prior discussions. Recheck whenever evidence changes, on recovery and immediately before publication. Reclassify covered work with the precise reason and link. Preserve reusable tests.
- Keep any future expansion separate from the authorized scope. Require explicit approval before engaging another repository. Compare external acceptance, time to first review, available work and contribution requirements before proposing additions.
- **Exit test** — Two eligible issues on the same day surface independently. Repeated pages produce no duplicates. A new competing PR invalidates a ready proposal. A failed scan preserves the cursor. The twelve historical ready proposals reconcile with their observed coverage and holds.

## 1C. Parallelize the work under one campaign owner

- Extend [ownership](../delivery/campaign.py), [pass recording](../delivery/upstream_brief.py) and [dispatch](../delivery/upstream_loop.py). Keep one controller responsible for authority and remote writes. Replace the global pending intent with per-task claims bound to run, item, evidence revision, worker and expiry.
- Reserve tasks atomically under a short lock. Workers return patches, test logs and proposed actions from isolated worktrees. Reject results if the head, base, hold or claim changed. Reconcile live process handles and remote receipts before reclaiming work. A timeout alone cannot trigger a duplicate job.
- Start with one PR repair worker, one discovery worker and one implementation worker. Let spare capacity take other eligible work. Scale toward 6–10 investigations and 3–5 implementations only after measuring CPU, memory, disk, API and model limits. Use lightweight reads concurrently even when builds must queue.
- Check disk before dispatch and after every pass. Reserve estimated peak build space plus host headroom and account for other jobs. With only 3.4 GiB free at audit, serialize heavy builds or defer those that will not fit. Remove only completed, owned, reproducible scratch and keep cleanup receipts.
- **Exit test** — Race two workers on one revision and admit one. Demonstrate concurrent progress on two independent items. Kill a worker, change a base, exhaust disk and pause during a build. Confirm stale results cannot publish, unrelated tasks survive and pause stops all owned processes.

## 2. Reduce the time from verification to review

- Extend [publication](../delivery/campaign_publish.py), [receipts](../delivery/upstream_receipts.py), [handoff](../delivery/upstream_handoff.py) and [outreach](../delivery/upstream_outreach.py). Keep a single remote writer. Assemble reviewable batches with issue, exact base, patch, tests, risks and intended destination for each item.
- Reconfirm ownership, cutoff, policy, repository rules, contribution caps, draft requirements, overlap, head and test evidence immediately before each write. Bind approvals to exact revisions. Leave personal attestations to the author. Keep unsupported writes supervised.
- Reserve a durable receipt before sending. Verify the returned URL and remote head. Reconcile a lost response before retrying. Link the issue, route feedback immediately and preserve existing reviewer cooldowns and prior-contact checks.
- **Exit test** — Dry-run eligible and ineligible updates. Simulate a successful push with lost response, duplicate PR creation attempt, revoked approval, stale evidence, prior reviewer mention and cutoff mid-batch. Verify zero duplicate or unauthorized actions. Pilot one authorized update before widening release.

## 3. Roll out, measure and reverse safely

1. Replay offline, then compare read-only recommendations with the current selector for one day. Explain every missed actionable PR and false positive.
2. Enable one repository with independent local workers. Keep writes supervised. Expand only after recovery, pause, cleanup and duplicate-prevention tests pass.
3. Aim for a first substantive response within 30 minutes of actionable feedback and publication within 15 minutes of verification and authorization for eligible work. Report median and 90th percentile delays, approval waits and missed targets.
4. Review merges per week, merges per worker-hour, cohort conversion, time to review, closures, reverts and maintainer objections by repository and contribution type. Adjust allocation weekly. Never infer a win from more openings alone.
5. On duplicate writes, missed holds, unreliable ownership or resource pressure, stop dispatch, revoke worker claims, reconcile receipts and return to the previous single-worker selector. Preserve evidence. Never restore an old snapshot over newer remote outcomes.

Use independent switches for ranking, discovery, worker count and publication. Default to the current behavior on migration. Drain existing intents and reconcile uncertain writes before switching modes. A user pause or cutoff always wins. Keep the [campaign audit](autonomous-campaign.md#finish) mandatory.

Run focused tests for changed modules and the full suite before merging code changes.

```sh
python3 -B scripts/demo-brief.py
python3 -B -m unittest discover -s tests -q
```

## Decisions before deployment

- **Publication** — Proposed default is verified updates under an explicit policy and supervised batches for new PRs. Until a policy is approved, retain current supervision.
- **Repository expansion** — Proposed default is a separate shortlist for batch approval. The current ten remain the only authorized campaign scope.
- **Capacity** — Worker counts, polling intervals and saturation limits are pilot settings. Tune using measured workloads and GitHub limits. No new infrastructure spending is assumed.
