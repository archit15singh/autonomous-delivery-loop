# Choosing upstream work

Start with the active campaign brief. Resolve pending receipts and actionable
PR feedback before discovery. A portfolio is optional. It orders investigation
only. The existing claim, current policy, approval, scope and cutoff still
govern every action. Keep campaign data under the local state directory.

## Set up the roster

For a 250-target campaign keep the approved 100 and add 150 distinct projects
only when the operator has approved that scope. Preserve earlier coverage,
receipts, holds and deadlines. Use the same exact owner/repository names in
focus.json, coverage.json and intake-priorities.json. Never add a target from a score.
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
      "evidence": "See local review/42.md for the maintainer request, comparable merges, policy and regression command",
      "ratings": {"depth": 4, "acceptance": 3, "responsiveness": 4, "reproducibility": 5}
    }
  },
  "work_types": {"https://github.com/team/runtime/pull/7": "implementation"}
}
```

## Run each pass

After recording intake intent, run both commands from the checkout.

```sh
python3 -B -m delivery.portfolio "$state"
python3 -B -m delivery.intake_activity "$state"
```

Check newly changed issues first. Activity samples the newest issue and PR
in batches of 20. Paginate both feeds since each cursor before advancing it.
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
not calibrated probabilities. The repository subtotal is out of 50. Only
complete eligible issues with positive depth, acceptance and reproducibility
can enter the autonomous shortlist, scored out of 100.

| Factor | Weight | Strong evidence |
| --- | ---: | --- |
| Reputation | 25% | Recognized engineering organization and ecosystem adoption |
| AI infrastructure | 25% | Direct relevance to inference, training, agents or evaluation |
| Technical depth | 20% | Substantive correctness, performance or architecture improvement |
| Acceptance | 15% | Explicit maintainer need and comparable outside merges |
| Responsiveness | 10% | Recent timely substantive reviews of comparable changes |
| Reproducibility | 5% | Repeatable baseline failure and feasible exact-head verification |

Compare NVIDIA, OpenAI and Anthropic first alongside high-value AI infrastructure.
Prefer a tested issue over a speculative brand opportunity. Record any choice
that departs from the ranking. Recheck the current policy before publishing.

## Measure outcomes

Use an existing GitHub audit from delivery.upstream_cutoff. Use a preview
during the campaign and cutoff-github.json at reconciliation.

```sh
python3 -B -m delivery.portfolio "$state" --audit "$state/cutoff-preview.json"
```

Aim for ten verified merges daily, 100 repositories, 60 organizations and
50 priority merges. Mark priority projects in advance. Classify new PRs by
reviewed diff as implementation, testing, documentation or other. Aim for
75% implementation or testing. Missing labels remain in the denominator.
Flag any repository above 10% of new PRs. Keep following existing reviews
even at high concentration. Count distinct verified merges by date in the
cutoff timezone, including earlier PRs merged in the window. Show gaps,
blocked projects and missing evidence. Never open filler PRs to meet targets.
