# Run an ADL campaign across sessions

Implementation plan against `6f8fb79`. The campaign persists across sessions. One Codex goal owns the work at a time. The model chooses what advances the goal. ADL provides current facts, ownership checks, action receipts and recovery.

## What the user says

| Request | Expected behavior |
| --- | --- |
| Start ADL | Start the configured campaign once. A repeated start reports its status. It cannot clear a pause or renew a deadline. |
| Status | Read the campaign, last verified outcome, current owner, job or wake condition, scan freshness, free space and any intervention needed. Mark unknown host state explicitly. |
| Pause ADL | Block new work first. Stop and verify campaign execution, monitoring and scheduled wakes. Preserve unfinished work. |
| Resume ADL | In any session, recover the same campaign, reconcile interrupted actions and continue within the existing scope and deadline. |
| Prioritize existing PRs | Save a short preference for subsequent passes. It cannot expand permissions or remove holds. |

## Keep one source for each fact

- Track two prompts. `prompts/goal.md` defines upstream outcomes, continued intake, audit evidence and when to stop. `prompts/loop.md` describes one reusable pass. Link them from [AGENTS.md](../AGENTS.md). Keep changing facts out of both prompts.
- Point one local `.adl/active-campaign` file at the existing campaign directory. Bind it explicitly once. Never guess by modification time. A fresh session uses the canonical checkout so a different worktree cannot silently start a second campaign.
- Add one small `campaign.json` there for lifecycle, current owner, optional preference and host handles needed to stop or reconcile the run. Reuse atomic writes and short state locks. Keep the control operations independent of PR logic. Support only the existing upstream campaign initially.
- Keep scope and deadline in `focus.json`, permissions in the current authorization and holds, and progress in the existing brief, checkpoint, job records and receipts. Reuse the checkpoint's wake condition, cleanup and experiment. No second queue, model client, scheduler service or learning store.

## 1. Make the prompts runnable from a blank session

Start here. Add the two prompts, the pointer and a read-only status view. Use the existing [campaign brief](ci-follow-up.md#let-codex-choose-a-local-investigation). Replace references to the old dated goal during explicit onboarding. Leave unbound campaigns alone.

**Goal prompt outline** — Advance verified contributions in the active scope while authorized. Follow the loop until the review cutoff or verified early completion. Reconcile published PRs, confirmed merges and unresolved work against GitHub. Report the exact revision, next owner and unlock condition for each unresolved item. Renewal needs user direction.

**Loop prompt outline** — Recover pending work and check control state. Refresh stale facts. Choose one meaningful eligible action, explain why, verify the outcome, clean completed scratch, record evidence and optionally test a lesson. Continue immediately while useful work exists. If only external dependencies remain, record the signal to watch and yield. Escalate only when the whole campaign needs intervention. Capture uncertainty before retrying a write.

**Proof** — With a copied campaign and no chat history, recover the correct deadline, holds, outstanding intent and next check. A missing or ambiguous binding explains how to configure it and starts nothing.

## 2. Make pause and handoff reliable

After phase 1, add start, pause and resume beside status in one small control module. Use five persisted states. Running has an owner. Waiting has a wake condition. Paused requires explicit resume. Blocked requires a resolved campaign-wide obstacle. Completed requires a verified closeout. A failing PR alone does not block independent work.

- Claim ownership atomically with a unique run ID. Check it on each pass, checkpoint mutation and immediately before a side effect. A second session reports the owner. A takeover invalidates old runs only after reconciling their jobs and receipts. Never infer death from an old timestamp alone.
- Pause persists the stop and revokes ownership before waiting on long jobs. Stop campaign-owned workers, the observer and wake automation, then pause the native goal in its owning session. Verify each handle. Report anything still running or unverifiable. Preserve late results as evidence without reopening the campaign. An already submitted write may still finish.
- Resume checks the deadline and latest authorization first. Reconcile uncertain writes against remote state before retrying. A fresh session can take over a stopped run without repeating setup. After cutoff, permit reconciliation and audit only. A pause stays in force through cutoff until explicit resume.

**Proof** — Race two starts, pause during a job and while waiting, restart the host, trigger an old wake, then resume in a new session. Only one owner may proceed. Old work cannot dispatch or overwrite the resumed checkpoint. Verify missing host controls are reported as incomplete shutdown.

## 3. Connect the goal and one wake mechanism

After phase 2, let the native goal run repeated passes. Use [the monitor](../scripts/monitor-upstream-queue.sh) in explicit observation-only mode, including when an event runner or loop policy is configured. Guard the existing event and policy execution paths for managed campaigns. Reuse [action receipts](../delivery/upstream_receipts.py) and the existing execution lock for side effects. Keep model deliberation outside locks. Only allow unattended writes through paths that recheck ownership, scope, cutoff, holds and exact revision. Leave unsupported writes for supervised execution.

Use the existing observation cadence. Prefer a native live wait when the goal can wake itself. For recovery, validate one host wake mechanism in a disposable campaign. It must check campaign state and owner before invoking work. Wake for changed evidence, a due intake or retry, a completed job or cutoff. An unchanged scan should do no engineering work. Do not run two independent executors.

Automatically recover only a confirmed ordinary exit or diagnosed transient failure. Reconcile unexplained interruptions before proceeding. If the host cannot wake a closed session or stop a different thread, retain explicit “Resume ADL” and report the limitation. Never claim unattended recovery based on a monitor process alone.

**Proof** — Demonstrate two useful passes without steering, a quiet wait, one real wake and a stopped-session recovery. Simulate a lost response after a successful write. Verify one remote effect across retries. Check that lessons cannot override a pause or permission boundary.

## 4. Prove the handoff, then adopt

After phase 3, run focused tests and full discovery. Replay the existing campaign on disposable state with fake writes, a changed PR head, an expired deadline, a stale scan and a held item. Verify uninterrupted and resumed runs leave equivalent evidence. Exercise pause and resume from a separate session using only the short requests above.

For live adoption, inventory current jobs and schedulers, reconcile prior receipts, bind the existing state in place and verify status before activating one owner. Keep the existing authorization window. Begin with observation, then verify an eligible action through the guarded path. End with a cutoff audit. Record actual goal, scheduler, observer and worker states separately.

**Rollback** — Pause and confirm shutdown. Reconcile outstanding effects before returning to manual operation. Preserve checkpoints, holds and receipts. Removing a pointer must never silently reactivate a legacy executor.
