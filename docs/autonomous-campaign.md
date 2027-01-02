# Run one ADL campaign across sessions

From the canonical checkout, ask Codex to **Start ADL**, **Pause ADL**,
**Resume ADL** or show **Status**. The agent follows the [goal](../prompts/goal.md)
and [loop](../prompts/loop.md). ADL stores progress locally. The host runs the
agent. The [ADL skill](../.agents/skills/adl/SKILL.md) guides judgment.
This pilot supports local work, observation and policy-authorized
updates to verified fork branches. Use the recorded operator grant for
owner-led delivery. Unattended jobs retain their separate policy.

## Model and context

For a new owner session from this checkout use `python3 -B -m delivery.adl_codex start`
or, after an explicit resume request, `python3 -B -m delivery.adl_codex resume`.
Each opens interactive Codex on GPT-6.2 Sol Medium with a 64,000-token
automatic compaction threshold. The host may request workspace trust.
The launch prompt follows the ownership procedure below. Never launch a
second owner from a running loop. Existing chats keep their host model.
In an existing chat select Sol Medium in the host for routine work.
Neither command changes personal defaults.

Use one owner by default. Keep final verification, campaign decisions and
all external writes with that owner. Export the current `ADL_RUN_ID` for
the CLI helper launcher only. Follow the [native team procedure](../.agents/skills/adl/references/team.md)
for parallel tasks without sharing the run ID. A single CLI slot is shared by the
[queued worker](worker-pace.md), its [direct fallback](#on-demand-worker) and the advisory tasks below. Use the local watcher below for unchanged scans. When a
separate judgment is needed, pipe a focused question and relevant evidence
to one ephemeral read-only helper, for example
`python3 -B -m delivery.adl_codex triage < "$pass_dir/question.txt"`.
Choose the task by the work required.

| Task | Model | Use |
| --- | --- | --- |
| investigate | GPT-6.2 Sol Medium | Diagnose fresh review or test evidence while the owner works |
| triage | GPT-6.2 Sol Low | Compare new issue candidates and duplicates |
| monitor | GPT-6 Luna Medium | Interpret changed CI or review output |
| design | GPT-6.3 Astra Medium | Resolve a difficult design or persistent failure |
| review | GPT-6.3 Astra Medium | Independently check a substantial candidate and its tests |

Send the item ID, exact revision, question and short excerpts. Exclude
credentials, run IDs and unrelated history. Verify advice against the source.
If the helper fails, keep the work pending or handle it in the owner session.
Never infer permission, successful CI or a merge from a helper answer.

After compaction recover the current claim and [pass](../prompts/loop.md).
Keep the full snapshot for `note` and `--since`. Display it with
`python3 -B -m delivery.upstream_brief "$pass_dir/first.json" "$item"`
to inspect an item. Omit the ID for the summary. It retains review IDs,
holds, warnings, authorization and the last choice. Inspect the full roster
at activation and on scope changes. A summary never acknowledges an item.
Keep a short handoff with pending choice, head, job handles, evidence paths,
unresolved restrictions and next wake condition. Preserve the underlying
records. At a planned session change, follow the handoff procedure first.

## On-demand worker

Use the [queued worker](worker-pace.md) by default. Use direct dispatch
only if the queue is unavailable and the claim is valid. Record the reason
and confirm no lane or other helper is running before switching.
Fill the second Sol Medium slot whenever independent work is ready.
Dispatch before long tests or scans and refill on completion. Prefer an
eligible patch in a different repository. Otherwise send a fresh, scoped
question and evidence to the read-only worker in the background:
`python3 -B -m delivery.adl_codex investigate < "$pass_dir/question.txt" > "$pass_dir/findings.txt"`.
Track the handle and revision. Verify findings before use. Skip unchanged
inputs, held items and polling. Leave the slot idle when nothing qualifies.

For direct CLI patches use the worker command. It accepts a qualified or implementation proposal, a failing
PR, requested changes or a branch refresh. Apply the usual approval, hold,
project, disk and issue coverage checks first. Check the local repository
identity and exact upstream revision, including the live PR head for repairs.
Give the worker a short brief with the expected behavior and offline tests.

```sh
python3 -B -m delivery.adl_codex worker --primary "$owner_repo" --item "$item" \
  --repo "$local_repo" --base "$sha" --allow "$source" --allow "$test" \
  --output "$pass_dir/candidate.patch" < "$pass_dir/task.txt"
```

Use a tracked background process, save its handle, item, base and output
path in the handoff, then continue the primary task. Reuse the handle after
recovery. Do not wait, release ownership or retry the same assignment while
it runs. A busy CLI slot leaves native tasks available. The worker gets a disposable
checkout, no campaign claim, no network tools and no children. It checks
the claim at five-second intervals and discards the patch on lost ownership,
stale evidence or changes outside the file list. On pause revoke ownership
immediately, then verify the worker stopped. The owner inspects the diff,
rechecks live eligibility and the revision, records a separate intent before
applying the candidate and reruns tests before any push. Clean up after review.

Campaign helper token counts are under `$state/codex-usage/`. Include
failed attempts and flag incomplete receipts. Count each call once alongside
owner usage. Compare identical token counts at the reference model's rates,
label estimates separately from billed credits and report new PR cohorts
separately from inherited merges. Never treat a patch as a publication.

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

1. Follow the [default pace procedure](../prompts/pace.md) from preflight
   through shutdown. Read `status` and the current authorization. Use the returned `state` path
   as `$state`. Reconcile the previous owner, job handles and receipts. If
   outreach is pending confirmation in `outreach-receipts.json`, check the
   original thread for the recorded batch. Do not resend. Record a confirmed
   post with its comment URL and state `posted`. Leave unresolved attempts
   pending for supervision. If another agent is running, report its status.
   For a stopped session still marked running, follow the pause procedure first and confirm shutdown.
2. Run `python3 -B -m delivery.campaign start --owner "$label"` for first
   activation or use `resume --owner "$label"` on explicit resumption.
   Set `label` to a recognizable host session or job reference. Continue only
   when this claim returns a new `run_id`. Pass that value as `ADL_RUN_ID`
   to every owner command, including `upstream_next` mutations. In a persistent
   shell use `export ADL_RUN_ID="$run_id"`. Verify ownership with
   `python3 -B -m delivery.campaign check`. Never reuse a revoked claim.
3. On authorized goal activation, start or resume the host's native goal
   with the tracked goal prompt and verify its state. Reuse an active goal.
   Start or recover the [queued session](worker-pace.md#local-setup)
   and verify the worker and reporter. Run the loop while
   claimed. The CLI alone does not launch Codex. Use
   `sh scripts/monitor-upstream-queue.sh "$state" --observe-only` for a
   single GitHub scan when due. Keep just one observer.

For **Status**, use the read-only status command above. Report the latest
verified result, pending work, scan warnings, free space and next check.
`status` records local ownership. `host_status` reads the owner's Codex goal
from the local goals database in read-only mode, falling back to `unknown`.
Check `scan_age_seconds` and `pace_age_seconds` for stale observations.
Inspect `health` for actual worker, reporter and heavy locks, orphaned jobs
and interrupted work. A reporter older than 60 seconds needs investigation.
[Reconcile the build](worker-pace.md#one-heavy-command-at-a-time) before retry.
A missing heartbeat never authorizes a second worker or an automatic resume.
Verify actual goal, observer, worker and scheduler
activity separately. Mark unverified handles unknown even when local
ownership is clear. For steering, use
`python3 -B -m delivery.campaign steer "Prioritize existing PRs"`.
Preferences cannot change scope, permissions or holds.

## Standing approval

Use the operator's explicit authorization in the bound campaign and current
thread. A standing grant satisfies supervision for the actions it covers.
Revisit approval-only deferrals on changes to the grant. Never extend it to
a different campaign, held repository, personal certification or policy refusal.

Apply the [identity and outreach procedure](../.agents/skills/adl/references/contributor-checks.md)
before committing, pushing or contacting maintainers, including direct writes.
Standing approval does not override repository communication preferences.

The active owner can directly perform covered fork creation, commits, branch
updates, PR creation, issue coordination and reviewer outreach. Before each
write verify ownership, deadline, actor, live scope, project rules, holds,
contact eligibility and exact revisions. Record intent in the checkpoint.
For PR updates verify the author's fork and branch, preserve existing commits,
test the exact candidate tree on the current base and push by fast-forward
only. Stop on drift. Confirm the remote head, URL or exact comment and save
a receipt. Reconcile any uncertain result before considering another attempt.
Do not ask again for a covered action. Continue independent work on a real gate.

## Update a verified fork branch

The following command path governs unattended publisher jobs. Standing
approval does not create job entries or change the publisher's checks.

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

## Hand off an issue-backed contribution

Keep the issue, exact base, reproduction, candidate revision and scoped test
evidence together. Before supervised publication, refresh assignments,
discussion, live base and competing PRs. Follow the repository's draft and PR
body rules. Describe the affected behavior, fix, and actual tests. Include
a same-repository issue reference and use closing language when the PR
resolves it. Record the verified URL through
`upstream_next record … published` so later scans track the PR.

```sh
python3 -B -m delivery.upstream_next "$state" handoff "$proposal_id"
```

The read-only handoff rechecks issue coverage for a ready proposal. For a
published proposal it checks the authenticated author's live PR and head,
GitHub's closing reference, the PR body, existing issue notes by the author
that link to the PR, draft status, review decision and pending review requests.
A note can be useful to a reporter even when GitHub already links the PR. Use
one concise note with the verified URL, the fix and how it was tested where the
project welcomes it.

Run `python3 -B -m delivery.upstream_next "$state" handoff --all` to audit
published proposals with issues. The command keeps verified rows when a lookup
fails and returns a nonzero status for an incomplete audit. Recheck failed
lookups before counting issue notes or review outcomes.

Keep review requests on the PR unless the project asks for a different
channel. Use repository-assigned reviewers or the
[reviewer discovery and outreach workflow](ci-follow-up.md#let-codex-choose-a-local-investigation)
after checking the current head, CI, holds, existing requests and cooldowns.
Use one appropriate contact and record the resulting request or comment URL.
Continue monitoring the PR through questions, changes, merge or closure.

New PRs and comments use the owner workflow above. Before each remote
mutation, record the intended repository, subject, exact head or branch, and
action in the campaign checkpoint. Store the returned link in the same
receipt. After a failure or interruption, read the remote branch, PR, or
thread for the intended outcome before any retry. Keep uncertain outcomes
pending for supervision.

## Wait or escalate

Finish the [pass](ci-follow-up.md#let-codex-choose-a-local-investigation)
including cleanup. Choose the next check from the observed dependency,
intake needs or cutoff. A quiet observer scan alone needs no new decision. Allow the watch to detect evidence changes between due checks. With an ISO timestamp including offset,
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
Stop only campaign-owned workers, observer and wake automation. Interrupt
and close native children through the owner host and verify their status. Preserve
receipts, job references and any in-flight results. Pause the native goal
in its owning session. Verify local status and each host handle separately.
Report incomplete shutdown if any remain active or inaccessible. A fresh
session must reconcile already submitted actions before resuming. Start,
scheduled wakes and a machine restart must all respect an explicit pause.

## Finish

At cutoff, use the verified campaign author to run
`python3 -B -m delivery.upstream_cutoff "$state" --author "$author"`.
Check the resulting `cutoff-github.json`, reconcile unresolved PRs against
live evidence, and run `upstream_next "$state" handoff --all` to verify the
issue and review handoffs before delivering the goal audit. Then run
`python3 -B -m delivery.campaign complete --reason "$summary"`.
For verified early completion only, run the audit with `--preview` and
use `complete --early --reason "$summary"` after confirming all scoped work
has ended. Stop remaining observers and wakes. Verify local completion
before marking the native goal complete. A new deadline requires user direction.
