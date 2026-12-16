# Working on ADL

From the repository root, use Python 3.11 or later. Edit tracked source in
`delivery/`, scripts and tests. Keep generated bundles, receipts and campaign
state under `.adl/` local. Use disposable state for tests.

| Task | Start here | Focused test module under `tests.` |
| --- | --- | --- |
| Change the [offline demo](scripts/demo-brief.py) | Check that the replay test catches the output change before updating the [README example](README.md#quickstart), then rerun it | `test_brief_demo` |
| Read a [campaign brief or checkpoint](docs/ci-follow-up.md#let-codex-choose-a-local-investigation) | [upstream_brief.py](delivery/upstream_brief.py) | `test_upstream_brief` |
| Explain eligibility or proposals | [upstream_next.py](delivery/upstream_next.py), [upstream_queue.py](delivery/upstream_queue.py) | `test_upstream_next`, `test_upstream_queue` |
| Recover an uncertain action | [events](delivery/upstream_events.py), [loop](delivery/upstream_loop.py), [receipts](delivery/upstream_receipts.py) | `test_upstream_events`, `test_upstream_loop` |
| Resume factory work | [factory_resume.py](delivery/factory_resume.py) | `test_factory_resume` |
| [Verify a candidate](docs/candidate-verification.md) or [runtime](docs/product-runtime.md) | [candidate.py](delivery/candidate.py), [product_runtime.py](delivery/product_runtime.py) | `test_candidate`, `test_product_runtime` |

Run `python3 -B scripts/demo-brief.py` offline. Run the relevant test, for example
`python3 -B -m unittest tests.test_brief_demo -q`. Run
`python3 -B -m unittest discover -s tests -q` before merging code changes.

## Operate ADL

For “Pause ADL”, run `python3 -B -m delivery.campaign pause` immediately,
then verify shutdown using [the operator guide](docs/autonomous-campaign.md).
For start, status, steering or resume, use that guide from the canonical
checkout. Run the [goal](prompts/goal.md) and [loop](prompts/loop.md)
only after claiming the campaign. A status request is read-only.

## Resume a campaign

Read `python3 -B -m delivery.upstream_next "$state" brief` with the supplied
campaign directory. Check warnings, unfinished receipts and `last` before
selecting work. If `last` exists with a null result, resume that choice.
Compare the starting PR head in `last.head` (when present) with `items[id].head`.
Use a fresh snapshot for the result and cleanup. If the head or feedback changed, omit `--handled`
and verify the new revision remains in `review`. Reconcile uncertain writes
before retrying. Check current authorization and holds before external actions.

## Resume factory work

After a context reset, recover the active milestone from the canonical factory checkout with `python3 -m delivery factory resume`. For a tracked pull request, add `--pr <url>` to check GitHub, the run index and the action ledger. Check the current user request before acting on saved notes. [Recovery procedure](docs/loop-recovery.md)
