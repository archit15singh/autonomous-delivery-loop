# Moving a PR toward acceptance

Apply [contributor checks](contributor-checks.md) to every contact.
A pending run alone never warrants an approval request.

Read the latest maintainer request, subsequent replies and the exact revision reviewed. Distinguish approval on an older commit, current mergeability, draft status and required checks. Check the repository's current contribution rules. If author certification is missing, identify who must certify and what would follow. Never sign on their behalf.

When changing a shared fixture, find its companion files and the suites that consume the corpus. Run those checks alongside the package tests. In Mermaid #9523 the package tests passed while the paired label fixture, v12 parity hashes and YAML snapshot disagreed. Verify regenerated changes against the intended inputs and exclude unrelated output. After a new push, inspect the visual report for that revision before checking off visual review. Leave maintainer approval to the maintainer.

Before reporting that an approval gate cleared, match the check’s app or details URL to the provider and verify the original run ID on the current head. A check named `build-test` on Emscripten #28722 was running on CircleCI while GitHub Actions run 51383594615 still needed approval.

Before calling CI green, compare the current head’s commit statuses, check runs and Actions workflows. A successful aggregate can omit workflows awaiting approval. For example, OpenAPI Generator #26204 had four successful CircleCI jobs while five Actions workflows still required approval. Record each provider’s result, the pending run IDs and who can unblock them. Check mentions in the PR body as well as review requests and comments before considering outreach.

Compare failed jobs to the same job and matrix on the untouched base. For approval-held checks that turn red, compare run IDs and job counts before starting a build. Zero jobs provide no failing test. If behind, establish whether an update is required and what it would fix. Preserve maintainer commits. Retest when relevant evidence changes.

When a failure also occurred on the base, revisit the deferral after upstream changes. Compare the PR's merge base with the current target branch and inspect intervening fixes to the failing path. A PR can remain mergeable while still testing older code. Check the corresponding matrix on the new base and reproduce the relevant behavior before syncing. Verify the resulting PR diff, preserve the author's history and follow each new hosted run. A controlled reproduction alone cannot establish what caused an earlier hosted failure.

Examples from earlier campaigns include hosted workflow approval in Testcontainers and PyPika, sign-off in Cedar and overlapping fixes in Herdr. Verify the specific PR. A reviewer suggestion never grants outreach authority.

Use the [handoff procedure](../../../../docs/autonomous-campaign.md#hand-off-an-issue-backed-contribution) for authorized publication. Record the verified URL and head. Confirm the closing link, draft status, requested reviews, prior contacts and cooldowns. Avoid duplicate requests. Report confirmed merges with timestamps and commit IDs from GitHub, and report closed-unmerged PRs separately.
