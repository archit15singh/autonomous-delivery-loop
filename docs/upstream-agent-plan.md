# A thinner harness for upstream contributions

Proposed implementation plan · December 17, 2026 · Based on dfa53e6 and the local merge-path monitor changes.

Phases 1 and 2 are available as an [opt-in local pilot](ci-follow-up.md#let-codex-choose-a-local-investigation).
The existing observer and executor defaults are unchanged.

## Design

Give the existing Codex session one question per pass. **What can we do now that most improves the chance of a meaningful merge?** It can inspect more evidence, pursue an eligible contribution, look for a new issue, or wait. It explains its choice in one sentence and records the observed outcome.

Keep factual checks in Python. Keep comparative judgment in Codex. Use the current session, GitHub tools, observer and files. Skip a new model client, DAG engine, database and background worker.

Example pass — a small green PR needs a maintainer. Another PR has a new review asking for a regression test. Codex can pick the second PR, read the thread, reproduce the problem and run the test. If publication is held, it preserves the tested revision and records what would unblock it. An unchanged scan should leave the first PR waiting.

## 1. Ship a read-only brief first

**Scope** — Add a pure projection and a proposed `python3 -m delivery.upstream_next "$state" brief` command alongside [the current selector](../delivery/upstream_next.py). Document the Codex pass in [CI follow-up](ci-follow-up.md). Leave the monitor, dispatch, ranking and live campaign files untouched.

- Read scope and cutoff from focus, the existing holds and authorization record, scan health, PR observations, proposal history, deferrals and receipts. Use the optional merge report for feedback and blockers. Its refresh can fail independently of the board. Label missing, conflicting or stale evidence and point to the source.
- Show the objective, unfinished attempts, changed feedback, current opportunities, external waits by owner and any intake due. Include stable item IDs, head or proposal revision and links to detailed evidence. Keep full logs and comment bodies available on demand. Show all in-scope changes, including those outside the first 30 PRs. Visibility grants no permission.
- For the first slice, support a supplied prior snapshot for comparison. Without one, show a baseline. Compare meaningful facts such as head, base, check results, feedback versions, holds and proposal transitions. Ignore scan timestamps. A single scan's delta can miss changes between agent turns.
- Keep one logical view. GitHub owns remote facts, proposal history owns local progress, policy owns permissions and receipts own attempts. Rebuild the brief on demand. Avoid a second editable copy of those facts.

**Proof** — Use synthetic snapshots in tests and replay a local copy privately. Assert zero writes and network calls. A new comment survives two intervening scans, a stale report cannot imply readiness and an unchanged snapshot produces no new change. Compare serialized brief size with the existing inputs. Review a real choice before expanding scope.

## 2. Let Codex choose and remember the result

Depends on the brief. Update the documented campaign instructions first. The [event dispatcher](../delivery/upstream_events.py) chooses one event and the [optional policy loop](../delivery/upstream_loop.py) separately chooses the first eligible action. A session reading files can bypass both selectors. Verify the actual launch mode before enabling changes. Keep one executor per campaign.

- Ask Codex to choose a next step from the brief or request more evidence. Show the full eligible set without a mandatory score order. Separate repository scope, holds, reviewer cooldowns, author-only work and permission checks from preferences such as queue size. Preserve existing exclusions during the pilot. Surface a useful excluded item for reconsideration without acting on it.
- Start in read-only comparison mode. Compare the old choice, the model's choice and the reason on the same snapshots. Permit a different answer. Evaluate whether the choice is supported, allowed and advances work. Then pilot local investigation and tests in one session.
- Reuse proposal history and action receipts. Persist only missing pass information in one atomically replaced local checkpoint, including last acknowledged fact versions, selected item, intent, result reference and next wake condition. Acknowledge only handled changes. Keep unresolved work visible even if its facts stay unchanged.
- On wait, record the external dependency and next meaningful check. Preserve time-based intake, cutoff, pending verification and failure recovery. The observer can keep polling. A running Codex goal may still receive turns, so measure actual model invocations separately from skipped work.

**Proof** — Replay a green review-only PR alongside actionable feedback, a held ready patch, no eligible work, a new issue and a changed head. Verify that waiting survives restart, changed evidence reopens work and a read-only comparison never calls an executor.

## 3. Guard execution and recovery

Depends on a useful local pilot. Reuse [receipt history](../delivery/upstream_receipts.py) and the existing lock in [cycle](../delivery/upstream_loop.py). Only extend the policy executor if it is used for the pilot. Keep the model outside the lock.

1. Prepare an eligible action with its existing decision key. Have Codex return a key or wait. Model text never supplies permissions or an executable command.
2. Under the lock, reload policy and evidence, rebuild eligibility and match the key. Reject absent, changed, duplicate, held or expired choices without falling back to the first item. Recheck current GitHub facts, repository rules and authorization immediately before a write.
3. Record intent before execution. Verify the exact remote result and store its receipt. Reconcile an interrupted or uncertain write against GitHub before any retry, even after a revision change.
4. For session-driven writes, use the same guarded command path. Inventory any direct tool paths first. Keep unsupported operations manual and outside automated execution. Existing approval boundaries remain in force.

**Proof** — With mocked GitHub, inject a changed head, revoked permission, simultaneous selection, interrupted write, a successful write with a lost response and cutoff during deliberation. Expect zero unauthorized writes and at most one remote effect per intent. A fresh observer alongside unfinished execution must appear as separate statuses.

## 4. Remove work only after measuring it

Run the same fixture sequence through both paths. Track repeated investigations of unchanged blockers, time from feedback to first useful action, context size, missed actionable feedback and duplicate writes. Treat merges as a longer-term outcome influenced by maintainers. Require fewer repeated investigations, no lost feedback in replay and zero unauthorized or duplicate effects before switching defaults.

Keep the existing per-pass disk check and cleanup receipts. Move routine checks into the pass boundary once ownership, active-job and retained-evidence tests exist. Automate cleanup only for proven disposable campaign scratch. Report exceptions. Derive observer freshness and last agent result from existing records. No automatic restart on an unexplained interruption.

Retire redundant ranking or report code only after checking its consumers. Add repository outcome summaries only if they improve observed decisions. Stop after the brief and local pilot if they deliver the benefit.

**Rollback** — Return the session to the existing `next` workflow, disable the optional selection path and reconcile pending receipts before resuming. Keep existing file formats and the cutoff audit intact. Never run old and new writers together.

## Verification baseline

Run from the repository root. The merge-path monitor is optional. Run its tests separately when available.

```sh
python3 -B -m unittest tests.test_upstream_next tests.test_upstream_events \
  tests.test_upstream_loop tests.test_upstream_queue \
  tests.test_monitor tests.test_upstream_brief
```

Run full unittest discovery before changing defaults. Use temporary state and fake remote responses throughout testing.
