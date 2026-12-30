# Choosing the next repository

Original offline plan. See [current repeat intake rules](portfolio.md#repeat-intake-and-pacing) for the implemented trial. This is one small experiment within the [merge plan](merge-throughput-plan.md). It needs no new service, scheduler, database or campaign authority.

## Build goal

Given the same local evidence, help the agent pick a substantive issue that a maintainer is likely to review. Preserve every existing PR obligation, project rule and route to discovery. Stop after an offline comparison and a recommendation. Running the [campaign goal](../prompts/goal.md) is a separate decision.

In the historical 14-day comparison, 45 of 124 ADL PRs and 100 of 151 Perfloop PRs merged. Among decided PRs the rates were 82% and 80%. A few repositories dominate the repeat-work gap. Treat responsiveness as a hypothesis and keep room for unfamiliar projects.

The December 30 local snapshot had 93 issue records, all marked ineligible. Changing issue weights alone would leave the shortlist empty. The first decision to examine is where the agent looks for new work.

## What ADL already does

| Area | Existing behavior to preserve | Where to look |
| --- | --- | --- |
| Operate and recover | Claim, pause, observer, cutoff, receipts, disk checks and cleanup | [Operator guide](autonomous-campaign.md), [loop](../prompts/loop.md) |
| Discover and qualify | Roster, tiers, issue coverage, activity cursors, holds, project rules, substantive work first | [Portfolio](portfolio.md), [coverage procedure](../.agents/skills/adl/references/coverage.md) |
| Choose and resume | Brief, changed revisions, intent, unfinished actions and lessons | [Brief](../delivery/upstream_brief.py), [follow-up](ci-follow-up.md) |
| Learn and follow up | Merged PR history, review evidence, CI repair, reviewer preferences, outreach and handoff | [Learning](../delivery/upstream_learning.py), [merge paths](../delivery/upstream_merge_paths.py), [review](../.agents/skills/adl/references/review.md) |
| Verify and report | Reproduction, tests, external evidence, verified merge audit and optional post-merge work | [Replay](upstream-replay.md), [GPU](gpu-testing.md), [cutoff](../delivery/upstream_cutoff.py), [LinkedIn](linkedin.md) |
| Deliver and evaluate | Candidate grading, repair, factory runs, publication, console, runtime environments, canaries, impact and review evaluation | [Verification](candidate-verification.md), [factory](factory-operations.md), [runtime](product-runtime.md), [evals](../evals/README.md) |

The existing PR queue uses historical learning. The portfolio ranks new work separately. Merged PR history alone omits unanswered submissions. Preserve both paths. A project with open PRs may already be receiving useful feedback.

## Offline build sequence

| Step | Deliverable | Stop condition |
| --- | --- | --- |
| Freeze behavior | Record the current revision, local changes and test results in a disposable copy. Capture the brief and expected choices for recovery, feedback, eligibility and discovery. | Resolve any baseline discrepancy before editing. |
| Simplify only where useful | One isolated cleanup with a before and after comparison. Skip if there is no clear duplication. | Any output difference beyond frozen environment values blocks the cleanup. |
| Compare decisions | A local table with timestamp, available options, original choice, proposed choice, source, wake condition and reason for any difference. | Where historical options cannot be reconstructed, report the gap. Do not substitute today's roster. |
| Make the smallest useful change | A procedure edit if the evidence is visible. Otherwise test one missing fact in the existing brief. | Keep the original behavior if there is no demonstrated benefit. |
| Verify and stop | Report improved, unchanged, worse and unknown decisions, regression results, unresolved risks and a rollback diff. | No live trial, publishing or scheduler changes under this build goal. |

### Cases to agree on before editing

| Frozen evidence | Expected result |
| --- | --- |
| Unfinished receipt or changed revision | Reconcile the receipt or inspect the new revision before intake. Never repeat an uncertain write. |
| Fixable CI on a crowded project | Repair the existing PR first. |
| Two unanswered PRs and an equally strong alternative with active review | Prefer the alternative and preserve the first project for a recheck. |
| Bot-only activity with incomplete history | Keep human response unknown. |
| Prior merge and a current project hold | Hold wins. An invitation alone cannot clear it. |
| Unfamiliar project with a maintainer-backed regression versus a familiar project with a cosmetic issue | Investigate the regression. |
| No eligible saved issues | Check discovery and cursor rotation. Never revive a rejected issue from its score. |

Keep decision evidence local. Evaluate choices before revealing later outcomes. Count a change as better only if it satisfies a predeclared case that the old choice missed. Inspect every worse case. Require at least one supported improvement on real history and no unresolved regressions before recommending adoption. This tests decision quality, not a future merge rate.

Run the focused suite from a disposable copy before and after each increment, then run the full checks below.

```sh
python3 -B -m unittest tests.test_portfolio tests.test_intake_activity tests.test_upstream_brief tests.test_upstream_next tests.test_upstream_queue tests.test_upstream_learning tests.test_upstream_merge_paths tests.test_upstream_cutoff -q
```

## 1. Keep cleanup independent

Start with navigation and cross-links. Preserve historical plans, CLI names, JSON fields, examples, prompts, skills and state paths. Do not delete apparently unused files or combine ranking functions. Compare against the working tree including local changes. A clean checkout alone omits current features.

For any later code cleanup, isolate one mechanical edit. First capture a regression test for the affected behavior. Compare identical offline inputs before and after, freezing time and disk values. Require identical brief options, order, reasons, holds, versions, receipts and recovery behavior. Stop and revert that edit on any unexplained difference. Keep behavior changes in a separate review.

## 2. Try one decision rule offline

Use existing brief, coverage, review history and merge paths. After recovery, outstanding reviews, fixable CI and handoffs, compare otherwise similar eligible investigations within the existing priority and tier. Keep the six weights and coverage rotation.

- Prefer recent evidence that someone can review this kind of work, such as a maintainer requesting the fix or reviewing a comparable outside PR. Cite the evidence in the existing choice reason. One old merge is weak evidence.
- When two open contributions are confirmed to be waiting for a first human response, favor another qualified project. Record what would change the choice. Reconsider on review, closure, merge or an explicit invitation. Stricter project rules always win. Continue repairs on every existing PR.
- Count distinct PRs. Exclude author and bot activity. Track workflow approval separately. Missing, stale or incomplete history means unknown. Never infer silence from an open count or infer eligibility from a reply. Keep unfamiliar repositories in rotation.

Example — A has two unanswered fixes. B has a comparable maintainer-requested bug with a reproducible failure. Investigate B. If A requests a revision, handle it before either new issue.

Replay real, timestamped decisions using only evidence available at each choice. Include cold starts, repeat success, stalled batches, competing fixes, holds, stale scans and restarts. Record the original pick, alternative, evidence and reason. The [queue replay](../scripts/replay-adl.py) covers PRs only. Label missing historical intake data unknown and use explicit fixtures for edge cases. Replay cannot establish hypothetical merges.

## 3. Decide whether any code is needed

If the brief already supports the better choices, keep the rule in the [ADL procedure](../.agents/skills/adl/references/coverage.md) after review. If a missing fact repeatedly changes decisions, expose only that fact with its source in the existing portfolio brief. Check snapshot invalidation and compatibility with older state. If choices do not improve, stop. Defer fixed effort splits, extra polling, predictive scoring and new persistence.

Before adoption, require zero missed obligations, unauthorized options, duplicate actions or lost targets. Run the offline demo, factory self-check and full unit suite from [the repository guide](../AGENTS.md). Compare skips and warnings as well as failures. A documentation change can be reverted independently.

Only in a separately authorized run, use existing notes and audits to compare mature 14-day cohorts. Track verified meaningful merges per week, first human feedback, unanswered PRs, substantive share and repository coverage. Show raw counts and equal-repository results. Separate inherited work and immature PRs. Keep the 75% substantive target and 10% concentration alert. Reverse the trial if review duties or safeguards regress.
