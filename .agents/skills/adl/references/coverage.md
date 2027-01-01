# Running a broad upstream campaign

## Set the roster once

Honor the user-approved count and preserve existing targets. Select reputable public software projects,
not lists or mirrors. Use GitHub's recent activity, stars, open issues and
evidence of merged work by outside contributors. Record the candidate pool,
sampling method, observed dates, exclusions and source responses. A sample
of merges shows that a path exists. It cannot give an acceptance rate.
Screen contribution and AI rules. Never rotate out a target, expand scope
or change a deadline just to improve a metric.

## Each pass

1. Verify the campaign claim, brief and live observer. Resolve outstanding
   intents before choosing new work. Prioritize author-actionable PRs.
2. Read the coverage ledger in the campaign directory. Compare every entry
   with focus.json and reconcile proposals, published URLs and verified
   GitHub outcomes. Keep all open PRs in the observer regardless of tier. Follow the
   [tier procedure](../../../../docs/portfolio.md#operating-tiers) and verify
   that focus, coverage and priorities agree before acting.
3. For discovery, start with projects without an outcome or active effort.
   Rotate by least recent inspection, respecting live contribution limits.
   Check current API budget. Batch read-only requests, preserve failures and
   advance each successful cursor independently. Review issue and PR feeds
   separately. Keep the sample time, source and candidate URLs. A recent
   sample is not exhaustive. Use [discovery](discovery.md) for paginated
   changes and older issues. Do not keep scanning the same few projects.
4. Read project and subtree rules, issue context and competing work. Check
   AI, CLA, sign-off, assignment and communication requirements directly.
   Never claim a human review or certification that did not happen. If the
   contribution cannot proceed, record why, who can unblock it and the next
   signal. Continue elsewhere without soliciting routine approval.
5. Before qualification or a build, search PR titles by component and
   symptom as well as issue number. Check duplicate reports and follow
   replacement links in closed PRs. Compare the actual behavior and files
   before deciding there is overlap. For example, ECharts #21404 had only
   a withdrawn PR linked directly. Searching open dataZoom PRs surfaced
   #21668 under #21649 for the same single-timestamp slider bug.
   Record a qualified issue in the normal proposal history. Reproduce the
   problem, verify a focused solution, deliver under the operator grant,
   confirm the remote head and closing link, then follow CI and reviews.
   Preserve distinct issues, proposals and PRs even within one repository.
   A closed PR without a merge leaves the project uncovered.
6. Update coverage after every meaningful change. Keep the last intake time,
   evidence path, next owner and blocker per repository. Report counts for
   sampled, qualified, published and merged projects separately. Count only
   verified in-window GitHub merges with commit and timestamp. At the cutoff,
   reconcile the whole roster and explicitly report remaining gaps.

## Before taking another issue in the same project

For comparable eligible leads in the same tier and priority, favor a recent
maintainer request or a timely review of similar outside work. When the portfolio reports a cooldown, defer new
work there until feedback, closure or merge releases it. Recheck live
before opening. A pair of new PRs alone is too early to judge.

Use only current, complete discussion and review evidence. Exclude author
and bot activity. Track workflow approval separately. Treat gaps as unknown.
Use the existing choice reason to cite the evidence and explain any repeat.
Reconsider on feedback, closure, merge or an invitation. This preference
never blocks repairs, changes project limits or removes a discovery target.

## Repeat intake

With a verified claim and an intake intent, run
`python3 -B -m delivery.intake_activity "$state" --queue` from the checkout.
An idle lane compares changed reports from the ten most recently updated open
issues per eligible repository. Check all queued outputs. Confirm invitations,
ownership and existing work live before investing in a reproduction. A linked
closing PR excludes a report from screening. Other links still need review. Without `--queue` it stays read-only. The GitHub query compares the most recently updated issue and PR with
each discovery cursor. It never advances cursors. The model chooses work.

- Check `activity` entries with issue changes first. Read all pages since
  the saved cursor for chosen projects. Check PR-only changes for newly
  covered or reopened leads. Save the scan start only after reviewing both
  feeds. Treat missing or partial results as unknown.
- An empty entry means no newer timestamp was seen. Use that time to test
  a qualified fix or search older issues with explicit maintainer interest.
  Rotate older searches across targets and record the query and outcome.
  Before querying, compare the repository, filters, sort and page with
  prior searches in coverage.json. Reuse a matching snapshot to find
  unreviewed leads. If exhausted, advance the page or change the search.
  Save the next cursor with the query and evidence path. Refresh a known
  lead live before acting or when its wake condition changes.
  This hint cannot rule out edits or deletions. Reconcile the complete
  feeds periodically and whenever a specific lead warrants it.
- A project with only candidate or dropped proposals can return to discovery
  for independent issues when ADL owns the next step and no gate applies.
  Keep each prior deferral in force. Missing proposal records stay represented.
  Keep `represented` projects under review, including stalled proposals. Inspect `recheck` for changed project rules, agreement evidence
  or returned human work. Neither list grants permission or drops a target.
  Recheck live holds and local instructions even for discovery projects.
