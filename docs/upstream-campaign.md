# 33-PR upstream campaign

The target is three verified, non-draft upstream PRs in each of 11 repositories. Verification uses the exact upstream base and candidate with a real CLI, UI, API, or CI replay. The PR or linked evidence records the commands, observed change, and test limits.

For the application, CLI, and SDK test coverage of each submitted PR, see the [local verification audit](upstream-local-audit.md).

## Deadline snapshot

The 10-hour window ended on November 21, 2026 at 08:19:28 UTC. GitHub was audited at 08:29 UTC. **21 of 33 target slots** were filled across seven repositories. Two extra Herdr Core submissions brought the campaign to **23 verified non-draft upstream PRs**. The remaining work included **3 upstream drafts** and **10 verified public fork candidates**, nine for the original targets and one additional OpenCode fix. No campaign PR had merged at audit time.

| Repository | Target slots filled | Drafts | Fork candidates | Shortfall | Review and CI at audit |
| --- | ---: | ---: | ---: | ---: | --- |
| Herdr Core | 3 / 3 | 0 | 0 | 0 | Linux and macOS passed. Required Windows jobs fail on the upstream base with the default Zig/MSVC combination. [Windows evidence and existing fixes](#herdr-core-windows-ci). [#352](https://github.com/herdrdev/herdr-core/pull/352), [#353](https://github.com/herdrdev/herdr-core/pull/353), [#356](https://github.com/herdrdev/herdr-core/pull/356) |
| Harbor | 0 / 3 | 0 | 3 | 3 | The PR descriptions require human-written first and final drafts. [Contribution guide](https://github.com/harbor-framework/harbor/blob/main/CONTRIBUTING.md#communication) |
| OpenCode | 3 / 3 | 0 | 1 extra | 0 | PR check summaries passed. Separate Actions runs require approval. [Queue Undo replay](#opencode-queue-undo-review). [#65284](https://github.com/anomalyco/opencode/pull/65284), [#65291](https://github.com/anomalyco/opencode/pull/65291), [#65314](https://github.com/anomalyco/opencode/pull/65314) |
| Schemathesis | 3 / 3 | 0 | 0 | 0 | Independent replays and Read the Docs passed. First-contributor workflows await maintainer approval. [#6198](https://github.com/schemathesis/schemathesis/pull/6198), [#6199](https://github.com/schemathesis/schemathesis/pull/6199), [#6200](https://github.com/schemathesis/schemathesis/pull/6200) |
| act | 3 / 3 | 0 | 0 | 0 | Independent replays and visible checks passed. Separate Actions runs require approval. [#6265](https://github.com/nektos/act/pull/6265), [#6266](https://github.com/nektos/act/pull/6266), [#6267](https://github.com/nektos/act/pull/6267) |
| Promptfoo | 3 / 3 | 0 | 0 | 0 | Observed checks passed. The newer maintainer head on #12535 also passed exact local CLI and watcher replays. [#12534](https://github.com/promptfoo/promptfoo/pull/12534), [#12535](https://github.com/promptfoo/promptfoo/pull/12535), [#12536](https://github.com/promptfoo/promptfoo/pull/12536) |
| OpenHands SDK | 0 / 3 | 3 | 0 | 3 | Each draft still needs the contributor's own HUMAN note before review. Separate Actions runs require approval. [#7040](https://github.com/OpenHands/software-agent-sdk/pull/7040), [#7041](https://github.com/OpenHands/software-agent-sdk/pull/7041), [#7047](https://github.com/OpenHands/software-agent-sdk/pull/7047) |
| Inspect AI | 3 / 3 | 0 | 0 | 0 | Corrected examples ran and visible checks passed. Separate Actions runs require approval. [#6699](https://github.com/UKGovernmentBEIS/inspect_ai/pull/6699), [#6700](https://github.com/UKGovernmentBEIS/inspect_ai/pull/6700), [#6701](https://github.com/UKGovernmentBEIS/inspect_ai/pull/6701) |
| Dagger | 0 / 3 | 0 | 3 | 3 | The workflow requires an issue claim and author DCO sign-off. [Contribution guide](https://github.com/dagger/dagger/blob/main/CONTRIBUTING.md#contribution-workflow) |
| Argo Rollouts | 0 / 3 | 0 | 3 | 3 | The PR checklist requires author DCO sign-off. [PR template](https://github.com/argoproj/argo-rollouts/blob/master/.github/pull_request_template.md) |
| Herdr App | 3 / 3 | 0 | 0 | 0 | Hosted checks and targeted application replays passed. [#1295](https://github.com/herdrdev/herdr-app/pull/1295), [#1297](https://github.com/herdrdev/herdr-app/pull/1297), [#1300](https://github.com/herdrdev/herdr-app/pull/1300) |
| **Total** | **21 / 33** | **3** | **10** | **12** | **Seven repositories met their targets.** |

Across the 26 upstream submissions made within the window, six had passing observed checks and no detected approval gate, 15 had at least one workflow requiring approval, and five shared the Herdr Core Windows failure. The Windows upgrade PRs are open and require upstream review. Exact head audits use both the PR check summary and Actions runs. [CI follow-up method](ci-follow-up.md)

## Additional verified work

| Repository | Submission status | Behavior and evidence |
| --- | --- | --- |
| Herdr Core | [Open PR #362](https://github.com/herdrdev/herdr-core/pull/362) | The host sees Herdr’s persistent-terminal capabilities without an unconditional delegation instruction. The exact skill discovery and compiled CLI replays passed. [Codex replay](https://gist.github.com/archit15singh/8c5cc76b5c9db90dc99fabc9bd85ad98) · [Hosted replay](https://github.com/archit15singh/autonomous-delivery-loop/actions/runs/44877944182/job/136766704895) |
| Herdr Core | [Open PR #363](https://github.com/herdrdev/herdr-core/pull/363) | `hc ls --table` prints the terminal table with captured stdout. Default pipe output and `--json` still return JSON. [Live CLI replay](https://github.com/archit15singh/autonomous-delivery-loop/actions/runs/44878574564/job/136768628450) |
| OpenCode | [Verified public fork](https://github.com/archit15singh/opencode/commit/f4e9cf9979923d2c1b187d0dd33e9335d329dce6) | The built web UI reaches Home when `Array.prototype.toSorted` is absent. GitHub denied PR creation for the authenticated account. A different contributor opened [PR #65360](https://github.com/anomalyco/opencode/pull/65360) for the same issue after the deadline. [Issue #65348](https://github.com/anomalyco/opencode/issues/65348) · [Browser screenshots and replay](https://github.com/archit15singh/autonomous-delivery-loop/tree/fdfeec7e17149b67e24b9a24b8f59d5a4eff9ced/docs/evidence/opencode-65348) |

After the deadline, [Herdr App #1306](https://github.com/herdrdev/herdr-app/pull/1306) opened with 34 passing local native-render tests. Platform CI was still running at the audit. [Exact local replay](https://gist.github.com/archit15singh/97a0363fdf1ae0f1bc2756d92219ef8b)

## Verified fork candidates

Each row links an exact candidate commit and a replay that shows the before-and-after result. Candidate SHAs can change during submission. Verification must follow the submitted head.

| Issue | Verified behavior | Candidate and evidence |
| --- | --- | --- |
| [Harbor #4414](https://github.com/harbor-framework/harbor/issues/4414) | The Pi compatibility option changes the gateway request from a rejected developer role to an accepted system role. | [Commit](https://github.com/archit15singh/harbor/commit/7b624095caa6720de01390ddf3a9a6f06fd269c6), [replay](https://gist.github.com/archit15singh/e529620bd6f065b966a0f2fca43dbe3a) |
| [Harbor #2805](https://github.com/harbor-framework/harbor/issues/2805) | Docker retry recovers from a seeded name conflict after a failed cleanup and preserves a neighboring project. | [Commit](https://github.com/archit15singh/harbor/commit/d91fcb7affe403a6a1c39bf720647305f6099d57), [replay](https://gist.github.com/archit15singh/eb6535de6bbc3f398f3da75b58f0a55e) |
| [Harbor #2223](https://github.com/harbor-framework/harbor/issues/2223) | A dataset name containing double underscores keeps its metric and displays its full title. | [Commit](https://github.com/archit15singh/harbor/commit/5274acdd682eb102a03a73e7e88ee551cc635bbd), [replay](https://gist.github.com/archit15singh/d37ecd2552c0cba67ab4fc672e5713fe) |
| [Dagger #13559](https://github.com/dagger/dagger/issues/13559) | The docs export and index use the same 144 canonical routes with resolved includes and absolute links. | [Commit](https://github.com/archit15singh/dagger/commit/cbc171fa4bdf23e63720741c679e372a0d587c74), [replay](https://github.com/archit15singh/autonomous-delivery-loop/blob/f5942b82faef956c37720995b5b5f3215781f0da/verification/dagger-13559.md) |
| [Dagger #13610](https://github.com/dagger/dagger/issues/13610) | The TypeScript SDK advertises the Node versions its dependency supports. The install matrix also checks a loopback SDK request. | [Commit](https://github.com/archit15singh/dagger/commit/6173169373d078cbb366e5c39cf80ed9b76332ff), [replay](https://github.com/archit15singh/autonomous-delivery-loop/blob/4a0ebe5e8475f94bf082e1e78a0b1097d04f06d6/verification/dagger-13610.md) |
| [Dagger #14081](https://github.com/dagger/dagger/issues/14081) | Released API references load only their release schema. The next reference loads its own schema. The glossary loads neither. | [Commit](https://github.com/archit15singh/dagger/commit/d3e63374bbd83702d623858e7098fe642a801446), [browser and release CLI evidence](https://gist.github.com/archit15singh/9a80b382706620a43f1752be09e94884) |
| [Argo Rollouts #4837](https://github.com/argoproj/argo-rollouts/issues/4837) | The documented recovery restores live NGINX canary routing while preserving the stable Ingress UID. | [Commit](https://github.com/archit15singh/argo-rollouts/commit/7d64fd23f32237314b498053688c32fc29b1fdbd), [live replay](#argo-rollouts-4837-live-nginx-replay) |
| [Argo Rollouts #2958](https://github.com/argoproj/argo-rollouts/issues/2958) | The controller accepts the documented ALB exact-header configuration, writes the routing annotations, and cleans them up. | [Commit](https://github.com/archit15singh/argo-rollouts/commit/4d0c34291171404cef26cd769a2613c45b847657), [replay](https://github.com/archit15singh/autonomous-delivery-loop/blob/5a6f62ba222e3e9a9a348440e4b6633563ea8cd5/verification/argo-2958.md) |
| [Argo Rollouts #1232](https://github.com/argoproj/argo-rollouts/issues/1232) | The analysis examples execute as written through the production evaluator for scalar, list, and map results. | [Commit](https://github.com/archit15singh/argo-rollouts/commit/34e0ea257586a035bc3f5beb4824635e4a34fbeb), [replay](https://github.com/archit15singh/autonomous-delivery-loop/blob/27943c903b6b9864cf467303098d4a24349d1dc5/verification/argo-1232.md) |

## Argo Rollouts #4837 live NGINX replay

The exact candidate's controller ran in an isolated kind Kubernetes 1.35.0 cluster with ingress-nginx 1.15.1. A stale restored owner reference triggered `TrafficRoutingError`. The documented recovery deleted the generated canary Ingress, after which Argo recreated it with the destination Rollout UID and preserved the stable Ingress UID.

| Observed state | HTTP with `X-Canary: always` | HTTP with `X-Canary: never` |
| --- | --- | --- |
| Before the simulated restore | Green canary | Blue stable |
| Generated canary Ingress absent | Blue stable | Blue stable |
| After Argo recreated the canary Ingress | Green canary | Blue stable |

The fixture simulated the stale reference and briefly paused the Argo controller to measure traffic while the object was absent. The replay covers the controller and NGINX HTTP behavior in that cluster. A full Velero restore was outside the replay. Both documentation revisions built, and the candidate's NGINX reconciler tests passed.

- Base `8c9c5ad2182ba7757bb6a35e79d2051afc31feee` and candidate `7d64fd23f32237314b498053688c32fc29b1fdbd`.
- Commands and pinned versions in the [replay script](https://github.com/archit15singh/autonomous-delivery-loop/blob/b42d8f6734f95f6b1401d3dd34c623e4f3b95fba/verification/argo-4837.sh). [Hosted job](https://github.com/archit15singh/autonomous-delivery-loop/actions/runs/44867542476/job/136734486497). [Raw evidence](https://github.com/archit15singh/autonomous-delivery-loop/actions/runs/44867542476/artifacts/14692149489).


## Herdr Core Windows CI

The required Windows check fails before tests on image `20261116.315.1`. On that same image, the pinned upstream base reproduces the failure with Zig 0.16.0 and the default MSVC 14.52. Selecting the installed MSVC 14.44 headers and libraries through `ZIG_LIBC` passes native Clippy and the full Windows suite on the base and all three exact PR heads.

| Windows Server 2025 run | Native build and tests |
| --- | --- |
| Upstream base and default MSVC 14.52 | Clippy exited 101 in Ghostty with `STL1000`. |
| Same base and MSVC 14.44 for Zig | Clippy and the full suite passed, including all 39 Windows integration tests. |
| PRs #352, #353, and #356 with MSVC 14.44 for Zig | Clippy and the full suite passed on all three heads, including all 39 Windows integration tests per head. |

[Upstream issue #361](https://github.com/herdrdev/herdr-core/issues/361) · [Default-toolset control](https://github.com/archit15singh/autonomous-delivery-loop/actions/runs/44869513082) · [Passing base](https://github.com/archit15singh/autonomous-delivery-loop/actions/runs/44868708546) · [Passing PR matrix](https://github.com/archit15singh/autonomous-delivery-loop/actions/runs/44869165909)

Two already-open upstream upgrades also passed native Clippy and all 39 Windows integration tests on image `20261116.315.1` with the default MSVC 14.52 and Zig 0.17.1. These runs verify the current upgrade heads independently. The original required check on the three campaign PRs remains red.

- [#289](https://github.com/herdrdev/herdr-core/pull/289) at `6826d5ab3bdd3cee09e501a0c35499f384f01ad4` passed with the minimum Ghostty update for Zig 0.17. [Replay](https://github.com/archit15singh/autonomous-delivery-loop/actions/runs/44870385734/job/136743367076)
- [#290](https://github.com/herdrdev/herdr-core/pull/290) at `48b044651cc565c5017c634d69df4734468bac31` passed with the newer Ghostty API. [Replay](https://github.com/archit15singh/autonomous-delivery-loop/actions/runs/44870385734/job/136743367363)

## OpenCode Queue Undo review

At exact head `39cf7a3c64128c0bce7bc6378488a3e72ed65b80`, clicking Undo after delivery tells the user the prompt was already sent and preserves the draft. All 50 production-build browser cases and 69 focused tests passed. The hosted Strobe check matched 26 draft encodes per typing run on both sides. Cursor moves produced 5 and 6 encodes across the two baseline launches, so Strobe reported no exact comparison for that case. Timing remains unverified.

[OpenCode #65314](https://github.com/anomalyco/opencode/pull/65314) · [Review replay](https://github.com/archit15singh/autonomous-delivery-loop/tree/a2cd92e2052dc03c18c1ab396955daa7fd217bdd/docs/evidence/opencode-64648) · [Strobe run](https://github.com/archit15singh/autonomous-delivery-loop/actions/runs/44869930492/job/136741952701)

## Reviewer discovery

The queue monitor refreshes `reviewer-candidates.json` when the active review-ready PRs or their heads change, and otherwise at most daily. Candidates are human repository affiliates who formally reviewed recently merged PRs in the same directories. The report includes the PRs and paths behind each suggestion.

Run `python3 -m delivery.upstream_reviewers <state-dir> --pr <url>` for an up-to-date shortlist. Read the PR discussion and repository contribution guidance before reaching out. When maintainer outreach is appropriate, append `--tag <login>` to post one mention. The command rechecks the live head and review gate, and skips anyone already participating or mentioned. It refuses to post when a reviewer or team is already requested or when the harness has previously tagged someone.

### Event-driven execution

The queue keeps its ten active and twenty backburner slots. Readiness is
computed independently for both tiers inside the campaign focus. New review
feedback takes precedence over routine refreshes. Holds and out-of-focus
entries stay observation-only. A deferral is tied to the head and evidence that
caused it.

The monitor refreshes the read-only board and records work in
`upstream-events.json` in the campaign state directory. A stable PR head,
action and evidence fingerprint produce one event. When no unhandled action
remains, schedule one intake pass per campaign-local day, capped at one
candidate. The campaign cutoff takes precedence over all other work.

Set `DELIVERY_EVENT_RUNNER` to an authorized executable to consume events.
The monitor passes the absolute state directory as the first argument and one
JSON event on stdin. The runner must read the saved loop, revalidate the
evidence and return one JSON object on stdout with `outcome` and `evidence`.
Supported outcomes are `advanced`, `verified`, `decision`, `no_candidate` and
`blocked`. The cutoff requires `verified`. Only the first three outcomes are
printed by the monitor. Without a runner, the monitor writes the durable outbox
for the supervising session. A failed runner leaves the event eligible for a
retry. Revalidate external state on retry before performing any write.

At cutoff, collect GitHub evidence with
`python3 -m delivery.upstream_cutoff STATE --author LOGIN`. The command writes
`cutoff-github.json` and verifies merge attribution and commit IDs separately
from search. Reconcile the report with the queue for remaining gates and owners.
Use `--preview` before the deadline to write a separate interim report.

The monitor also refreshes `reviewer-candidates.json` and
`reviewer-outreach.json` for active PRs waiting on review or workflow approval.
It samples recent merged PRs once per repository, ranks reviewers with matching
file areas, and uses recent merge actors as fallback evidence. Merge evidence
does not establish workflow approval permissions. The outreach plan groups
PRs by repository, gate and suggested contact. Existing requests and mentions
suppress duplicate outreach. The default monitor only generates the plan.

### Account-wide merge readiness and maintainer outreach

1. Inventory open authored PRs from GitHub. Check pagination and keep the ten
   focus repositories first. Preserve repo, organization and PR holds.
2. Read the current head, CI, review requests, comments and inline threads.
   Record a next action and owner for every PR. Distinguish a clean PR awaiting
   merge, code review, held fork CI, licensing, human-only draft requirements,
   conflicts, and missing evidence.
3. Prioritize clean PRs and passing CI. Fix and test contributor-owned blockers
   before asking for review. Leave license signatures and human-only sections
   to the author. For a fork workflow approval request, include direct run links.
4. Check recent comparable PRs to find one relevant reviewer. Combine closely
   related requests into one comment for that person, even across sibling
   repos when the same maintainer owns them. Use one mention. Respect existing
   reviewer requests, mentions, responses, holds, and contribution rules.
5. With explicit outreach authorization, use
   `python3 -m delivery.upstream_outreach STATE APPROVED_BATCH.json`.
   Supply `login`, `gate`, `pull_requests` (first URL is the posting target),
   `heads` (a URL-to-SHA mapping), and the approved `body`. The sender checks
   live gates and discussion and looks for recent manual outreach. It allows
   at most one attempt for any included PR and one attempt per contact per
   seven days. A head change alone never warrants a repeat mention.
6. Keep the returned URL in the local receipt ledger. If the send result is
   uncertain, verify GitHub before any retry. The background monitor only
   recommends outreach. Schedule no automatic follow-ups.

### Autonomous decisions and execution

Run `python3 -m delivery.upstream_loop STATE --policy POLICY.json` to preview a
decision pass. The engine writes `autonomous-loop-plan.json` with the current
action, owner, and reason for each queue item. Add `--apply` to execute at most
one eligible action and record its outcome in `autonomous-loop-receipts.json`.
Place the trusted policy at `STATE/autonomous-loop-policy.json` or set
`DELIVERY_LOOP_POLICY` in the monitor environment to execute one bounded
pass after each scan. Use one execution mechanism per monitor. The campaign cutoff stops action execution. A missing job
or authorization leaves the item in the plan with its remaining gate.

| Live evidence | Next decision |
| --- | --- |
| Exact-head CI failed | Collect failure links and check names, then run the configured verification job |
| Conflict, branch update, or actionable review | Verify locally or in Lima, prepare a candidate, independently verify it |
| Passing CI awaits review, or fork CI awaits permission | Send an explicitly approved batch through the shared outreach guard |
| Clean PR with settled checks | Recheck the exact head and repository permissions, then merge where allowed |
| Qualified intake or a verified candidate | Run the configured repair or publication stage when eligible |
| Maintainer-only gate or standing hold | Monitor for a meaningful change |

Policy is a trusted local file. Defaults are read-only for GitHub.
`merge_repositories` maps allowed owner/repository names in lowercase to
`merge`, `squash`, or `rebase`. `approved_outreach` contains exact batch
manifests in the sender's format. Enable each permitted remote operation
explicitly in `authorized_writes` using `merge`, `outreach`, or `publish`.
An uncertain remote write reserves its subject until GitHub is reconciled.

`jobs` maps a PR URL or existing proposal ID to trusted stage jobs. Each job
has a fixed `argv` with an absolute executable and an optional `cwd`. Use a
local command by default. A Lima job sets `environment` to `lima`, plus
`limactl` and `instance`. Configure repository tests or benign fixtures
through these jobs. Repository comments and CI log text are evidence only.
They never supply executable commands. Use the existing factory proposal,
replay and verification commands from these jobs where they fit.

A job receives the selected action as JSON on stdin and returns one JSON
receipt with `outcome`, `evidence`, and the same `head`. The required stages
are `qualify` for new proposals, `verify` for existing PRs, then `repair`,
`verify_candidate`, and `publish` as appropriate. A `verify` receipt of
`reproduced` means the targeted problem was confirmed and repair can proceed.
A repair receipt supplies an exact `candidate` commit. Verification and
publication must echo that SHA. Publication returns the GitHub PR URL. The
engine reads back the open PR and checks its published head. The configured
publication job is responsible for preparing and pushing the verified branch,
respecting the contribution rules, and creating or updating the PR.

For proposals registered with `record --issue`, the loop checks GitHub
coverage before qualification, repair, candidate verification, and publication.
The receipt includes the existing PR links or the reason the lookup needs
review. Proposals for independently discovered defects can have no issue URL.

For the built-in GitHub publishing adapter, set `publish.adapter` to
`github_branch`. Supply `cwd`, `head_repository`, `branch`, `base_branch`, and
the verified `base` SHA. For a new PR, also supply the reviewed `title` and
`body_file`. The adapter rechecks the base, confirms the destination branch,
pushes without force, and reads back the exact published head. Existing PRs
use their existing head branch and must fast-forward.

Before pushing, the adapter checks author and committer identities on every
commit in the verified base-to-candidate range, even when HEAD points elsewhere.
Set the applicable project requirements under `publish.contributor`, for
example `{"dco": true, "require_signature": true, "public_email": true}`.
These optional flags reject missing sign-offs, untrusted or missing signatures,
and GitHub noreply addresses respectively. ADL never signs on your behalf.
