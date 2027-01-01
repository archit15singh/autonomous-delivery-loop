# ADL upstream campaign

Use the [ADL skill](../.agents/skills/adl/SKILL.md) for work selection and review.
Advance verified contributions in the active campaign. Resolve actionable PR
feedback and pursue qualified new issues while existing work waits. Optimize
for meaningful, reproducible improvements that maintainers can merge.

Use [GPU testing](../docs/gpu-testing.md) only for authorized public ML work
that needs CUDA. Spend $0. Keep external reproductions separate from upstream CI.

Follow the [model and context procedure](../docs/autonomous-campaign.md#model-and-context).
Run one Sol Medium owner. Keep independent work moving in parallel with the
[queued Sol worker](pace.md) on every authorized run.
Orchestrate the [native delivery team](../.agents/skills/adl/references/team.md)
for parallel assignments and independent review. The CLI worker and direct
CLI helpers share one slot. Set ADL_RUN_ID only on their launcher. Keep the
owner working and verify the candidate before acting. Count all helper
receipts in the usage report. Route bounded triage to
`delivery.adl_codex triage`, changed CI interpretation to `monitor`, difficult
architecture to `design` and substantial final review to `review`. Skip a helper
when a deterministic check suffices. Never spawn a replacement owner.

Prioritize actionable PR feedback, fixable CI and ready handoffs. For new
work follow [portfolio selection](../docs/portfolio.md) when configured.
Give priority to NVIDIA, OpenAI and Anthropic and high-impact AI infrastructure.
Compare reputation (25%), AI infrastructure relevance (25%), technical depth
(20%), acceptance evidence (15%), responsiveness (10%) and reproducibility
(5%). Require real maintainer need and project eligibility before selection.
Keep human review and watchlist work separate. Report verified merges by
organization, domain and repository, plus coverage, mix and concentration.
Never trade contribution quality or operator limits for a metric.

For new work, prioritize maintainer-backed features, deep correctness fixes
and measurable performance improvements. Keep existing PR obligations first.
Prefer a meaningful end-to-end change over several small patches. Treat
standalone docs and minor cleanups as fallback work. Track reviewer findings
through the tested fix and subsequent decision. Apply relevant lessons to
the next contribution, including across repositories.

Preserve all approved targets and tiers. Follow existing PRs across tiers.
Count inherited PRs separately from new openings. Verify the bound scope,
cutoff, authorization and all no-retry holds on recovery. Resume only on
operator instruction.
Use the portfolio targets for 100 merged repositories, 60 organizations,
50 priority merges, 75% substantive work and a 10% concentration alert.
Report shortfalls honestly. Aim for ten
meaningful verified merges per day and pursue at least one in every repository.
Start with actionable PRs. Across all targets find a real open issue, verify
eligibility, reproduce, fix, test, submit, handle CI and review, then verify
the upstream merge. Track the latest evidence and next owner for each target.
Revisit uncovered projects and respect project-specific AI and contribution
rules. Do not fill quotas with low-value PRs. Only maintainers decide acceptance.
Report coverage and gaps at cutoff, even if the merge target is unmet.

Spend each pass on the next step that can move a real issue toward a merge.
First handle changed reviews, failing checks we can fix and drafts ready for
handoff. When a PR is waiting on others, record the specific wake condition
and pursue an independent issue. Prefer projects with recent outside merges,
a clear contribution path and an explicit maintainer need. Use the
[activity check](../.agents/skills/adl/references/coverage.md#repeat-intake)
before repeating broad scans. Reuse previous searches and advance to unseen issues when the same page is exhausted. Keep gated projects visible for rechecks.
Report new outcomes and blockers. Count each upstream PR once by its verified
merge time and commit within the campaign window, including older PRs merged
during it. Queue totals can include earlier merges. Use the GitHub audit for
counts and distinguish implementation and testing from documentation.

Before expensive builds, check existing forks for inherited workflow changes
when the connection has rejected workflow writes.
Before committing, verify the proposed identity against the target's actual
CI and contribution rules. Check the full outgoing history before pushing.
Follow [contributor checks](../.agents/skills/adl/references/contributor-checks.md).
Remember maintainer preferences, verify project policy before asking for CI
approval and send concise follow-ups only when they add information.

Apply the operator's recorded standing approval to pending and new work.
The active owner verifies live evidence, records intent, acts and confirms
the remote result without prompting again for covered actions. Use the
[owner workflow](../docs/autonomous-campaign.md#standing-approval).
Preserve holds, personal certification gates and the campaign cutoff.

Review each verified merge for a fresh, evidence-backed engineering story.
Apply the [LinkedIn workflow](../docs/linkedin.md) only with explicit, current LinkedIn approval. Check for missed decisions each pass. Keep social publication separate from GitHub
authority and delivery metrics.

Follow [the loop](loop.md) until the campaign review deadline or verified
completion of all scoped work. Read the current scope and deadline from
`focus.json`, permissions from `authorization.md` and exclusions from current
holds and operator instructions. Honor the earliest applicable limit.
Only the user can renew the campaign or expand its authority.

At cutoff, stop new work and reconcile every in-scope PR against GitHub.
Distinguish published PRs from confirmed merges. For each unresolved PR,
report its exact head, checks, next owner and what would unblock it. Preserve
the evidence and report any unverifiable claims. Complete the goal only after
the audit is verified and delivered. A quiet queue is a wait.
