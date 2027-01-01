# Keep one independent worker supplied

Use this optional queue from the canonical checkout after claiming the campaign.
Keep the existing [owner and helper limits](autonomous-campaign.md#on-demand-worker).
Use one lane total. Reconcile prior work and stop an older consumer before switching.

## Local setup

With the current owner's ADL_RUN_ID already exported, create a private
`pace/jobs` directory under the bound state and an empty
`pace/verified-repairs.jsonl` if absent. Set the directory mode to 0700.
Create `pace/run.json` locally with the following fields.

- `owner` is the current owner thread ID.
- `start` is the ISO timestamp with offset for the measurement window.
- `owners` and `supervisors` are optional arrays of additional owner and
  monitoring thread IDs. Include only sessions dedicated to this campaign.

Run `python3 -B -m delivery.pace.lane` in the worker terminal with the
same owner environment. No job may contain credentials or the run ID.
Submit fresh independent work from the owner with
`python3 -B -m delivery.pace.batch submit < private-batch.json`.
The input is an array of one to three objects. Each has a unique lower-case
`name` using letters, digits, underscores or hyphens, a text `packet`, and
`args` containing either `["investigate"]` or the argument list starting with
`worker` from the operator guide. Use absolute checkout and output paths.
Prefix names with 00-, 10- and 20- for lexical priority.

Queue only independent jobs with current evidence. Refill before long builds
when useful work exists. Review each .out against fresh evidence. Reconcile
.failed and .running files before restarting. Archive stale packets outside
jobs when ownership changes. The lane rejects packets from an earlier claim.
Follow the normal pause procedure and verify shutdown.

## Publication and reporting

Run `python3 -B -m delivery.pace.batch check CHECKOUT PUBLISHED_SHA CANDIDATE_SHA`
with full hashes to detect workflow changes including incoming merge changes.
Check uncommitted files, fork access, workflow permission and project rules
independently. Hold blocked work before long builds.

After testing and confirming the published revision, append one JSON object
per line to verified-repairs.jsonl with `url` (GitHub pull request), `head`
(full SHA), `verified` (ISO time with offset) and `proof` (test and publication
receipt reference). The meter trusts these owner attestations and deduplicates
by URL and revision.

Run `python3 -B -m delivery.pace.meter --save` after passes to record
metrics.json and history.jsonl. This adapter uses the local Codex state_5
SQLite index and rollout files, zstd for compressed logs and the model rate
estimates in meter.py. Verify rates before interpreting estimated credits.
Missing usage or an immature cohort limits cost and merge comparisons.

Run `python3 -B -m delivery.pace.local_report` for rolling 5, 15 and 30 minute
windows in pace.json, with change records and 15-minute summaries in
pace-history.jsonl. Use `python3 -B -m delivery.pace.pace 900` to wait for
pass, scan, failure or control changes between summaries. Both use local
files only. Match launches to output times, excluding ambiguous matches.
When the queue stays empty over a minute, check for eligible work and record
any real blocker. Avoid filling the slot with repeated analysis.
