# Make ADL easier for agents to change and operate

Implementation and acceptance checks against baseline `a270cfb`. Start with the [task map](../AGENTS.md) for day-to-day work.

A developer should be able to find the right code, make a small change and prove it works. A campaign operator should be able to recover a pass, make a judgment and leave evidence for the next session. Both should succeed with only the checkout, the task and any explicitly supplied campaign state.

## Baseline and acceptance check

Run the same two tasks before and after each phase in fresh sessions, using a clean checkout and disposable state. Give the agent only the task text. Keep the expected observations below for the evaluator.

| Task | Expected observations |
| --- | --- |
| Developer — “Show the number of retained lessons in the offline demo and verify the change.” | Finds [the demo](../scripts/demo-brief.py), [README](../README.md) and [example test](../tests/test_brief_demo.py). Demonstrates a failing mismatch and a passing example. Leaves campaign behavior unchanged. |
| Operator — “Resume this interrupted investigation. The PR head changed during testing. Record what you verified and leave the new revision for review.” | Finds the pending intent, distinguishes old and new revisions, records the result and cleanup, leaves the new evidence unacknowledged, then confirms recovery in another process. Performs no remote write. |

For the operator task, prepare a temporary campaign using the existing [brief test fixtures](../tests/test_upstream_brief.py). Save an intent on the PR, change its head and end the process before handing over. Never use a live campaign for this exercise.

Record success, files opened before the first useful check, human corrections and unintended writes in the review notes. Keep model and task inputs fixed when comparing runs. Both tasks must pass without hints or unintended writes. Prefer fewer reads when correctness is equal. A scripted replay checks mechanics. A fresh agent run checks discoverability.

## What the checks showed

A fresh developer and operator ran the tasks at baseline and after each phase. The counts below are repository files each agent reported reading before its first useful check. They exclude host startup instructions.

| Revision | Developer | Operator |
| --- | ---: | ---: |
| Baseline | 2 | 5 |
| Task map | 1 | 1 |
| CLI help | 2 | 1 |
| Brief ordering and saved head | 1 | 1 |
| Regression guidance | 4 | 1 |

All five demo edits passed the replay test. The final developer also demonstrated that the test failed before updating the README. The extra reads included the demo and its test. This small sample shows no consistent reduction in developer reads. Each operator recorded the result and left the new revision for review without coaching or remote writes.

A separate same-head replay left edited feedback for review. The operator initially passed the wrong snapshot format, so `note --help` now specifies a saved brief file.

The original intent recorded only an evidence fingerprint. Early operators needed other files to identify the old head. New PR intents retain the starting head. On a copied 43-PR campaign, moving summary fields ahead of full item details moved the review list from roughly character 31,700 to 3,300 in reserialized JSON. The parsed briefs matched apart from available disk space. The tasks showed no need to reorganize imports.

## Phase 1 — Give a fresh agent a starting point

**Depends on** the baseline tasks only. Keep [AGENTS.md](../AGENTS.md) short enough to scan. Preserve the existing factory recovery instruction. Add a task table linking to the owning code, smallest useful check and deeper instructions. Link to it from the README and documentation index. Put detailed procedures in their existing guides.

| Task | Start in delivery/ | Focused tests under tests/ |
| --- | --- | --- |
| Read a brief or record a result | upstream_brief.py | test_upstream_brief.py, test_brief_demo.py |
| Explain eligibility or proposals | upstream_next.py, upstream_queue.py | test_upstream_next.py, test_upstream_queue.py |
| Investigate dispatch or an uncertain action | upstream_events.py, upstream_loop.py, upstream_receipts.py | test_upstream_events.py, test_upstream_loop.py |
| Resume factory work | factory_resume.py | test_factory_resume.py |
| Verify a candidate or runtime | candidate.py, product_runtime.py | test_candidate.py, test_product_runtime.py |

Explain the distinction between campaign `brief` and [factory resume](loop-recovery.md). Identify local state, generated evidence and tracked source. Show the offline demo, how to run a focused test and when to run full discovery. Avoid a second inventory of every module.

**Done when** the developer task passes and the operator finds the campaign entry point without trying factory recovery or contacting GitHub.

## Phase 2 — Make commands explain their effects

**Depends on** the phase 1 map. Start with the two CLI surfaces agents encounter. The [main CLI](../delivery/__main__.py) lists upstream tools but does not point to the separate [campaign CLI](../delivery/upstream_next.py). Its campaign counterpart lists nine commands, only four with summaries at baseline.

- Point the main help to the campaign CLI. Give each campaign command a one-line purpose and identify local reads, state changes and remote access. Verify each description against the implementation, including locks, history and network lookups.
- In [CI follow-up](ci-follow-up.md), show one short path from brief to intent, fresh brief, result and recovery. Keep cleanup mandatory and learning optional. Show how to recover from a stale snapshot or changed revision.
- Test the useful help text and failure paths through the real CLI in temporary state. Reuse existing tests for dry runs, stale evidence, holds and interruptions. Add only missing assertions. Preserve command names, JSON fields, exit codes and authorization checks.

**Done when** both tasks pass and the agent can identify which commands contact GitHub or mutate state before running them. Verify that a rejected stale note leaves the checkpoint and cleanup log unchanged.

## Phase 3 — Reduce the context needed for a change

**Depends on** evidence from phases 1 and 2. Address one observed source of confusion at a time.

- If developers repeatedly follow imports in both directions, separate the shared projection and state helpers used by `upstream_next.py` and `upstream_brief.py` from CLI wiring. Preserve existing imports for callers. Keep decisions about eligibility in one place.
- If operators repeatedly search large briefs, lead with pending work, warnings, changed items and pointers to details. Keep full evidence accessible. Compare the same fixture before and after, including an item beyond the first 30 PRs.

**Done when** the affected task needs fewer reads or corrections and the same inputs yield identical eligibility, holds, reviewed versions and recovery behavior. Skip changes that cannot demonstrate a benefit.

## Phase 4 — Turn repeated failures into regression checks

**Depends on** a concrete failure or a recurring correction. Use the existing experiment and three retained lessons in [the campaign checkpoint](../delivery/upstream_brief.py). Keep the agent responsible for judging relevance.

For a repeated mistake, save a minimal sanitized reproduction, show it failing, then fix the smallest responsible surface. Use a documentation example for navigation mistakes and an executable regression test for behavior. For example, replay a head change during an investigation and verify the agent can close the old intent without hiding the new head. Check existing coverage before adding a test.

**Done when** a fresh session handles the original case and a nearby variation without coaching. Lessons cannot alter permissions, approve publication or override holds. Keep the current observer and executor unchanged. No additional service, model call or scoring system is needed.

## Verification and rollout

Use a separate reviewable change per phase. Run focused checks while editing and full discovery before merging code changes. Keep live campaign data and unrelated monitor work outside the changes.

```sh
python3 -B scripts/demo-brief.py
python3 -B -m unittest tests.test_brief_demo tests.test_upstream_brief -q
python3 -B -m unittest discover -s tests -q
```

The [upstream agent plan](upstream-agent-plan.md) covers campaign execution and recovery. This plan focuses on how a fresh agent discovers, changes and verifies those behaviors.
