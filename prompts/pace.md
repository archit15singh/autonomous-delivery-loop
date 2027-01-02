# High-throughput ADL run

Use this procedure only for an explicitly authorized run. Follow the [campaign
goal](goal.md), [pass loop](loop.md) and [operator guide](../docs/autonomous-campaign.md).
Sol is the single publishing owner. Follow the [native team procedure](../.agents/skills/adl/references/team.md)
at startup and every refill. Dispatch native agents alongside one serial CLI
worker. Keep preparing the next contribution during verification and publication.

Use the [heavy command guard](../docs/worker-pace.md#one-heavy-command-at-a-time)
for every build, install, test, index, lint or benchmark. Run native agents'
heavy checks through the owner. Never pass the claim to them. Check status
and reconcile health problems before dispatch. On startup expect missing
locks until the single worker and reporter are verified.

1. Check the canonical checkout against fetched origin/main. Preserve local
   edits. Read the binding, status, authorization, holds, pending work and
   cutoff. Verify previous processes stopped. Never compete with a live owner.
   On start or explicit resume use the current owner thread UUID, privately export
   the new ADL_RUN_ID and verify the claim. A pause or lost claim stops work.
2. After verifying the claim, follow [worker setup](../docs/worker-pace.md) for one visible worker with
   built-in reporting. Verify the lane, reporter and claim before relying on
   them. Reconcile old receipts and resume the pending choice. Refresh stale
   evidence before public actions. Keep one queue observer.
3. Read `python3 -B -m delivery.pace.flow next` and [stage the first eligible
   independent patch](../docs/worker-pace.md#prepare-the-next-patch) immediately.
   During intake, use `delivery.intake_activity "$state" --queue` with Python's
   module runner. Reuse its shared evidence through `delivery.pace.flow team`.
   When assignments and standby are empty, follow `next_wake`. If `older` lists
   repositories, run `python3 -B -m delivery.intake_activity "$state" --queue --older OWNER/REPO ...`
   with those names in portfolio order as API capacity permits. Check the team
   again after each batch. Retry names in `retry` with the same command only
   after resolving the API error. Never advance coverage from a sample.
   In parallel, use [public issue discovery](../docs/portfolio.md#explore-beyond-the-roster)
   with spare scouts. Compare evidence across projects before committing
   engineering time. Keep outside leads in read-only investigation until
   campaign scope covers them. Recheck project limits before taking
   independent work in a repository with an existing PR.
   Delegate read-only triage of distinct issues from the first batch
   immediately. Refill from standby on each completion before broad scans. Prioritize
   actionable PR follow-up, eligible patches and independent review alongside
   one next-issue reproduction when available. Verify the most promising
   lead immediately. A reproducible, unclaimed issue with maintainer demand
   can move to implementation while the worker finishes discovery. Prepare other
   jobs while it runs. Prioritize independent eligible patches with failing
   cases and controls. Group related fresh investigations. Skip leads already
   covered by another PR unless there is a concrete unresolved question.
4. Before a build, scan or context compaction, stage up to three ready jobs
   and up to three additional independent read-only investigations in reserve.
   Refill at one remaining. Never queue dependent work, repeat unchanged
   analysis or invent jobs to raise utilization. With no useful candidate,
   record why and the event that could change that decision.
5. On recovery check the claim, last choice, worker status, queue, completed
   outputs and pending receipts before dispatch. Verify each result. Check
   publication permissions before expensive builds and again before pushing.
   Record exact verified repairs. Preserve contributor, disk and cleanup gates.
6. Save the meter after each pass and at cutoff. Report startup delay, rolling
   utilization, idle gaps, patch attempts, published repairs, opened PRs,
   24-hour merges, inherited merges, estimated credits and missing evidence.
   Treat idle time as diagnostic. Resource deferrals and empty eligible queues are valid.
   Track accepted work separately. Use local change events and periodic
   summaries. Avoid repeated terminal reads or unchanging status turns.

Continue eligible work through the authorized cutoff, then reconcile and
report without extending the window. On pause verify shutdown separately.
