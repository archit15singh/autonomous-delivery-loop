# Choosing upstream work

Start with the active campaign brief. Resolve pending receipts and actionable
PR feedback before discovery. A portfolio is optional. It orders investigation
only. The existing claim, current policy, approval, scope and cutoff still
govern every action. Keep campaign data under the local state directory.

## Explore beyond the roster

Use the roster as a starting point. After checking actionable PRs, give an
available scout a public issue search alongside roster discovery. Rotate
terms, languages and date ranges based on actual yield. For example, set
`since` and `until` to dates in UTC and run from the checkout.

```sh
python3 -B -m delivery.explore "$state" \
  --query "regression language:Python updated:$since..$until" \
  --query "label:\"help wanted\" inference updated:$since..$until"
```

Each query reads one page. Follow `next_page` with `--page` on the same query.
When `narrow_search` is true, split the date range or topic to avoid
GitHub's 1,000-result search window. Treat incomplete results as partial.
Results exclude tracked repositories and engagement holds. Check actual
project adoption, contribution policy, assignments, linked work and full
discussion. A help label and sample code are screening hints. Record why
a lead matters and whether a local failing control is feasible. Narrow a
busy search by date or topic to fit the available GitHub API budget. Reuse
saved results until the evidence changes.

For a read-only comparison with qualified tracked issues, run
`python3 -B -m delivery.explore "$state" --compare reviewed.json`.
Use the issue URL as the key and supply all six ratings together. Example:

```json
{
  "https://github.com/example/runtime/issues/42": {
    "ratings": {"reputation": 3, "ai_infrastructure": 4, "depth": 5,
                "acceptance": 5, "responsiveness": 4, "reproducibility": 4},
    "work_type": "implementation",
    "evidence": "See review/42.md for the request, external merges and policy",
    "test_evidence": "See review/42.log for the failing control"
  }
}
```

The result is a research list. A scout can investigate an outside lead
without changing campaign files. Record selected leads in the handoff.
Before implementation or publication, verify the operator grant covers
the repository and reconcile the campaign scope, checkpoint and observer
using the [operator guide](autonomous-campaign.md). A ranked result
never modifies authorization or enters the worker queue.

## Set up the roster

Preserve earlier coverage, receipts, holds and deadlines. Use the same
exact owner/repository names in focus.json, coverage.json and
intake-priorities.json. Never add a target from a score.
Record group affiliations explicitly so that several SDKs from one company
count as one organization. Use project or foundation names where appropriate.

Each coverage.json entry needs a timezone-aware activity cursor, open_prs,
verified_window_merges, space-separated proposals and next_owner. Set
publication_gate for a personal or policy prerequisite. Example for one repo:

```json
{
  "team/runtime": {
    "cursor": "2026-01-01T00:00:00Z",
    "next_owner": "ADL",
    "open_prs": 0,
    "verified_window_merges": 0,
    "proposals": ""
  }
}
```

Use this shape in intake-priorities.json. The example is fictional.
Keep the factory report in portfolio.json separate from these inputs.

```json
{
  "repositories": {
    "team/runtime": {
      "organization": "Team",
      "domain": "inference",
      "priority": true,
      "lane": "discovery",
      "reason": "Check current policy and issue ownership before work",
      "ratings": {"reputation": 5, "ai_infrastructure": 5}
    }
  },
  "issues": {
    "https://github.com/team/runtime/issues/42": {
      "eligible": true,
      "work_type": "implementation",
      "evidence": "See local review/42.md for the maintainer request, comparable merges, policy and regression command",
      "ratings": {"depth": 4, "acceptance": 3, "responsiveness": 4, "reproducibility": 5}
    }
  },
  "work_types": {"https://github.com/team/runtime/pull/7": "implementation"},
  "work_depths": {"https://github.com/team/runtime/pull/7": 4}
}
```

## Operating tiers

The optional `tier_sizes` sets the initial allocation. For example,
`[50, 200, 250]` focuses on 50 projects, gives 200 the second tier, and
puts all remaining projects in monitoring. At 501 projects the third tier
contains 251, with no configuration change. Review actionable
PRs in any tier first. A tier never removes a hold or grants publication rights.

Run the portfolio again after evidence changes. The strongest qualified
issue per repository comes first, then repository scores. For equal discovery scores, prefer groups named in the optional
`preferred_organizations` list (exact profile organization names), then more
outside merges in a comparable sample, then older cursors. Use the same
sample size and date window for every cohort. Keep company preferences
out of issue scores and historical priority classifications. Keep open PRs in the second tier where possible. Activity includes
eligible discovery projects across all tiers. The `monitor` list marks
the tier 3 subset. Check represented and gated rows separately. When a
monitored project gains an invitation, verify it and record the full
issue assessment. A qualifying score promotes the project on the next pass.
Save the old and new ranks with the decision. Avoid treating a sampled fork
as proof of independent authorship or a lack of flagged files as permission.

The historical December allocation used `portfolio_domain` for reporting. Retain old
domain labels and priorities for historical comparisons. It included 100 AI
inference and training projects, 80 agent, SDK and evaluation projects,
60 GPU and compiler projects, 75 distributed systems and cloud projects,
60 database and data engineering projects, 75 language and developer tool
projects and 50 general engineering projects.

## Run each pass

After recording intake intent, run both commands from the checkout.

```sh
python3 -B -m delivery.portfolio "$state"
python3 -B -m delivery.intake_activity "$state" --queue
```

During a claimed run, `--queue` requests local screening on the existing lane.
Omit it for read-only analysis. Save large outputs locally and inspect changed
rows. Include a positive `estimated_minutes` for a qualified issue when evidence
supports an estimate. After priority, test evidence, score and reviewed merge
history tie, shorter estimates rank first. Unknown effort defaults to 60 minutes.
Check newly changed issues first. Activity samples the newest issue and PR
plus the ten most recently updated open issues per repo in batches of 20. Paginate both feeds since each cursor before advancing it.
Keep incomplete cursors intact. Check represented targets separately for
review or independent opportunities. Rotate older research into uncovered
projects when higher ranked targets have no fresh leads.

Keep human attestations, CLA, sign-off, hardware or review prerequisites in
`human_review`. Keep holds, prohibited work, no external PRs and unresolved
access in `watchlist`. Revisit on a policy or evidence change. A discovery
entry is for research. Set eligible true only after live policy, assignment,
competition, issue need, existing holds and testing access are verified.
Remove eligibility on any change. Do not infer acceptance from a generated SDK
update, employee contribution, bot approval or author association alone.

## Compare candidates

Rate each factor from 0 (no support) to 5 (strongest evidence). Record links,
dates and observations with the lead. The weighted sum divides each rating
by five before applying the percentage. Scores are comparative judgements,
not calibrated probabilities. The repository subtotal is out of 30. Only
complete eligible issues with positive depth, acceptance and reproducibility
can enter the autonomous shortlist, scored out of 100.

| Factor | Weight | Strong evidence |
| --- | ---: | --- |
| Reputation | 15% | Recognized engineering organization and ecosystem adoption |
| AI infrastructure | 15% | Direct relevance to inference, training, agents or evaluation |
| Technical depth | 20% | Substantive correctness, performance or architecture improvement |
| Acceptance | 25% | Explicit maintainer need and comparable outside merges |
| Responsiveness | 15% | Recent timely substantive reviews of comparable changes |
| Reproducibility | 10% | Repeatable baseline failure and feasible exact-head verification |

Rank eligible issues by the following bands, then by the existing score within
each band. Use the same depth scale when reviewing the delivered diff.

- **Substantial (4–5)**. A requested capability that works end to end, a
  cross-component correctness fix, or a measured performance improvement.
  Name the user impact and how to reproduce or measure it. A small diff
  can fix a deep problem.
- **Standard (3)**. A meaningful, bounded behavior change or regression test.
- **Fallback (1–2)**. Minor fixes or maintenance. Documentation and other
  work stay here at any depth. Choose these only for a specific user need
  when deeper eligible work cannot progress. Record why.

Use implementation, testing, documentation or other for work_type. Legacy
leads without a type rank by depth. Reassess them before selection. Avoid
inflating scope, splitting changes for volume or pursuing unrequested rewrites.
Keep docs and tests needed by a feature with the feature.

Use organization preferences only to break comparable discovery ties.
Prefer a tested issue over a speculative brand opportunity. Record any choice
that departs from the ranking. Recheck the current policy before publishing.

## Measure outcomes

Use an existing GitHub audit from delivery.upstream_cutoff. Use a preview
during the campaign and cutoff-github.json at reconciliation.

```sh
python3 -B -m delivery.portfolio "$state" --audit "$state/cutoff-preview.json"
```

Treat daily, breadth and concentration targets as reporting benchmarks.
Continue pursuing qualified work after crossing a benchmark. Mark priority projects in advance. Classify new PRs by
reviewed diff as implementation, testing, documentation or other. Aim for
75% substantial contributions. Only implementation or testing with a reviewed
depth of 4 or 5 qualifies. Missing labels stay in the publication denominator.
Report substantive_merges separately. Compare the old code/test mix using
implementation_or_testing_percent. Do not infer depth from a PR title.
Flag any repository above 10% of new PRs. Keep following existing reviews
even at high concentration. Count distinct verified merges by date in the
cutoff timezone, including earlier PRs merged in the window. Show gaps,
blocked projects and missing evidence. Never open filler PRs to meet targets.

## Review history

Add `--review-file findings.json` to the existing `note` command with
`--result` and a fresh brief after the observer sees the fix. Use one row
per regression, even when a comment describes several. Keep the file in
private campaign state. This fictional example shows one finding.

```json
[{
  "comment": "https://github.com/team/runtime/pull/7#discussion_r123",
  "reviewed": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "fix": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "cause": "Resetting the selection before replay erased click-only state.",
  "test": "click-only selection failed on the reviewed commit and passed on the fix. See logs/red and logs/green.",
  "ci": "Linux passed, Windows pending. See runs/42.",
  "reply": "https://github.com/team/runtime/pull/7#discussion_r456",
  "lesson": "Test consumers with independent event filters."
}]
```

Use the original reviewed commit even when GitHub moves the inline anchor.
Check the comment, tests, exact pushed head and CI directly. Omit reply
when none was sent. Status defaults to pending. Append an updated row on
new evidence. If the PR stopped being actionable after a push, use `note wait`
to attach findings to the immediately preceding PR result or update an
existing finding with the same comment, cause and revisions. A later decision
can reference that recorded fix after another push. Keep the original fix SHA.
New findings and pending updates still require the observed PR head.
For approved, changes_requested or resolved include evidence
with the same PR's review or thread permalink. Check the reviewer, decision
and revision live. An outdated thread or green build cannot prove acceptance.

Run `python3 -B -m delivery.upstream_next "$state" brief --review-history`
to list the full local history in order. The ordinary brief shows the five
latest distinct lessons. These records preserve observations under the
existing checkpoint lock. They do not contact GitHub or acknowledge work.

## Repeat intake and pacing

Use a fresh complete observer pass before selecting or opening new work.
The brief, activity scan and portfolio use the existing queue, discussions,
merged learning and review history. Old queues without creation times need
one refresh. No background service is required.

- For PRs at least 72 hours old, count a maintainer response or verified
  external merge by hour 72. Preserve the earliest response and source in
  merge-paths.json across edits and merges. This signal never approves a
  revision. A late merge without a known early response needs a complete
  discussion observed through hour 72 to count as a miss. Otherwise report
  it as unknown. Exclude unmerged closures and incomplete open discussions.
  At two samples replace the manual responsiveness rating with this share
  rounded to the nearest point out of five.
- Two open PRs each at least 72 hours old without human feedback place a
  discovery repository in cooldown until the count falls. Follow all
  existing PRs normally. Compare recent reviewed merges at equal scores.
  Two or more give preference. Preserve issue depth bands. Within each band
  prefer implementation and testing leads with a verified failing test
  or regression command in the issue's optional test_evidence field.
- There is no campaign-wide hourly submission quota. The legacy
  `next_opening` field stays null. Check local limits and cooldowns for each
  project before publishing independently verified work.
- Inspect history.needs_review links before repeating a closed approach.
  Record the verified reason, evidence link and next action as a short
  string keyed by PR URL under rejections in intake-priorities.json.
  Keep unexplained closures unknown. Read history.lessons on the next
  visit. Never infer a rejection reason from closure alone.

For longer follow-up run
`python3 -B -m delivery.survival "$state/cutoff-github.json"` read-only
when authorized. At 30, 60 and 90 days this compares the merge with the
historical base branch tip by commit date. Unchanged paths support file-level
survival. Touched paths need inspection for edits or reverts. Missing,
diverged and potentially truncated evidence stays unknown. Exclude immature
milestones. A campaign cutoff never grants a later run.
