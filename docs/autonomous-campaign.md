# Run one ADL campaign across sessions

From the canonical checkout, ask Codex to **Start ADL**, **Pause ADL**,
**Resume ADL** or show **Status**. The agent follows the [goal](../prompts/goal.md)
and [loop](../prompts/loop.md). ADL stores progress locally. The host runs the
agent. This pilot supports local work, observation and policy-authorized
updates to verified fork branches. Keep PR creation, comments and other
unsupported writes under supervision.

## Bind once

Before binding, identify the exact existing campaign, verify its scope, deadline,
authorization and holds, and reconcile active jobs and uncertain writes. Stop
prior executors and check for scheduled restarts. Use the tracked prompts in
place of older dated instructions. Set `state` to the absolute campaign directory.

```sh
python3 -B -m delivery.campaign bind "$state"
python3 -B -m delivery.campaign status
```

Binding configures the campaign without starting work. Reuse this checkout
and binding across sessions. If the binding is missing, locate the canonical
checkout before taking action. Never select the newest directory by guesswork.

## Start or resume

1. Read `status` and the current authorization. Use the returned `state` path
   as `$state`. Reconcile the previous owner, job handles and receipts. If
   another agent is running, report its status. For a stopped session still
   marked running, follow the pause procedure first and confirm shutdown.
2. Run `python3 -B -m delivery.campaign start --owner "$label"` for first
   activation or use `resume --owner "$label"` on explicit resumption.
   Set `label` to a recognizable host session or job reference. Continue only
   when this claim returns a new `run_id`. Pass that value as `ADL_RUN_ID`
   to every owner command, including `upstream_next` mutations. In a persistent
   shell use `export ADL_RUN_ID="$run_id"`. Verify ownership with
   `python3 -B -m delivery.campaign check`. Never reuse a revoked claim.
3. On authorized goal activation, start or resume the host's native goal
   with the tracked goal prompt and verify its state. Run the loop while
   claimed. The CLI alone does not launch Codex. Use
   `sh scripts/monitor-upstream-queue.sh "$state" --observe-only` for a
   single GitHub scan when due. Keep just one observer.

For **Status**, use the read-only status command above. Report the latest
verified result, pending work, scan warnings, free space and next check.
Check `host_status` and verify actual goal, observer, worker and scheduler
activity separately. Mark unverified handles unknown even when local
ownership is clear. For steering, use
`python3 -B -m delivery.campaign steer "Prioritize existing PRs"`.
Preferences cannot change scope, permissions or holds.

## Update a verified fork branch

Only the active owner may update an existing PR for a matching pending intent.
Check authorization, the `github_branch` job in `autonomous-loop-policy.json`,
the campaign author's fork and the exact base and candidate verification
receipt. Preview locally with `python3 -B -m delivery.campaign_publish "$state"`.
Recheck the live PR gates and revision. Use its returned key with
`python3 -B -m delivery.campaign_publish "$state" "$key" --apply`.
Verify the receipt and remote head. Resolve uncertainty before any retry.
If the push response was lost, run
`python3 -B -m delivery.campaign_publish "$state" --reconcile "$pr_url"`.
This reads GitHub and closes the receipt only if the candidate is confirmed.
Leave an unconfirmed write pending for supervision. Never manufacture or
relax policy to make a job eligible.

## Wait or escalate

Finish the [pass](ci-follow-up.md#let-codex-choose-a-local-investigation)
including cleanup. Choose the next check from the observed dependency,
observer cadence, intake or cutoff. With an ISO timestamp including offset,
run `python3 -B -m delivery.campaign wait --until "$until" --reason "$reason"`.
This releases ownership. Use the returned ticket for a foreground wait.

```sh
python3 -B -m delivery.campaign wake "$ticket" --watch --owner "$label"
```

Watch checks local state. It does not poll GitHub itself. On a new claim,
replace `ADL_RUN_ID`, refresh due evidence and continue. Otherwise stop.
A closed host session may need **Resume ADL**. No scheduler is installed.
When no independent work can continue without intervention, use
`python3 -B -m delivery.campaign block --reason "$reason"` and report the
specific decision or evidence needed.

## Pause and hand off

Run `python3 -B -m delivery.campaign pause` first. This revokes local ownership.
Check the returned GPU record. For any outstanding private job follow the
[cancellation procedure](gpu-testing.md#pause-or-recover) and verify it separately.
Stop only campaign-owned workers, observer and wake automation. Preserve
receipts, job references and any in-flight results. Pause the native goal
in its owning session. Verify local status and each host handle separately.
Report incomplete shutdown if any remain active or inaccessible. A fresh
session must reconcile already submitted actions before resuming. Start,
scheduled wakes and a machine restart must all respect an explicit pause.

## Finish

At cutoff, use the verified campaign author to run
`python3 -B -m delivery.upstream_cutoff "$state" --author "$author"`.
Check the resulting `cutoff-github.json`, reconcile unresolved PRs against
live evidence and deliver the goal audit. Then run
`python3 -B -m delivery.campaign complete --reason "$summary"`.
For verified early completion only, run the audit with `--preview` and
use `complete --early --reason "$summary"` after confirming all scoped work
has ended. Stop remaining observers and wakes. Verify local completion
before marking the native goal complete. A new deadline requires user direction.
