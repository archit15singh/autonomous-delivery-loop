# ADL · Agent Delivery Loop

**A thin harness for coding agents that work across pull requests and sessions.**

A maintainer replies on one PR. CI fails on another. Your agent restarts halfway through investigating a bug. ADL gives the next session a brief showing what changed, what it was doing, and which decisions still need a human.

The agent chooses where to spend its time. ADL keeps the evidence behind that choice and can independently verify a candidate against the behavior you expect.

[Try the loop](#quickstart) · [Run a campaign](docs/autonomous-campaign.md) · [Run with Codex](docs/ci-follow-up.md#let-codex-choose-a-local-investigation) · [Verify a change](#verify-a-change) · [Documentation](docs/README.md)

<a id="delivery-proof"></a>

[Find the code, focused tests and recovery steps](AGENTS.md)

## Quickstart

From the repository root with Python 3.11 or later, run the [offline demo](scripts/demo-brief.py).

```sh
python3 scripts/demo-brief.py
```

```text
Queue suggests Update documentation
Recovered choice proposal:greeting
Reason Investigate the user-visible greeting bug first.
Changed since checkpoint https://github.com/example/greetings/pull/42
Try next Test whitespace alongside empty strings.
Kept because The whitespace case exposed a second blank greeting.
```

The demo scripts the agent's choice so you can run it without a model, network access, or credentials. It starts a fresh process to recover that choice, simulates a new commit on PR #42, and shows how a follow-up test turns a suggestion into a lesson. It removes the temporary campaign when it exits.

## How the loop works

| Step | Agent | ADL |
| --- | --- | --- |
| Observe | Read the brief and inspect relevant feedback. | Compare current PRs, checks and proposals with the last checkpoint. |
| Decide | Choose an investigation, look for a new issue, or wait. | Show eligible options, holds and the existing selector's recommendation. |
| Investigate | Reproduce the problem and test a change. | Save the intent before work starts and keep it visible across restarts. |
| Clean up | Save proof, check active jobs, then remove completed campaign scratch. | Show free disk space and require a cleanup report for every result, including waits. |
| Learn | Try one improvement on a relevant pass and report whether it helped. | Carry the experiment and up to three useful lessons into future briefs. |
| Resume | Record the result and decide what would justify another look. | Track the evidence you reviewed and surface newer revisions. |

The **agent-led loop is an opt-in local pilot**. Unbound campaigns keep their existing observer and policy behavior. A recorded decision grants no authority to publish, merge, or deploy.

## Use an existing campaign

Point `state` at a campaign directory containing `focus.json` and `queue.json`. The brief reads local files and makes no GitHub requests.

```sh
state="$PWD/.adl/upstream-ci"
python3 -m delivery.upstream_next "$state" brief | python3 -m json.tool
```

Start with `last` and `unfinished` to recover work. Check `warnings` before relying on the evidence. Use `review` to find feedback and `options` to see which local investigations are available.

[Run a Codex pass](docs/ci-follow-up.md#let-codex-choose-a-local-investigation) to compare a choice with the queue, save intent, and acknowledge only the revisions you inspected.

## Verify a change

The [pilot contract](contracts/pilot.json) checks that a greeting service is ready and returns `Hello, world!` by default. Run it from a clean checkout.

```sh
revision=$(git rev-parse HEAD)
python3 -m delivery build --revision "$revision" --deployment local-1 --output .adl/bundle
python3 -m delivery stage --contract contracts/pilot.json --bundle .adl/bundle \
  --revision "$revision" --deployment local-1 --output .adl/evidence.json
```

Open `.adl/evidence.json` to see the verdict, revision and deployment. The [live delivery record](docs/live-delivery.md) follows a failed runtime check through repair and independent verification.

<a id="independently-grade-and-repair-a-candidate"></a>
<a id="impact-evidence-and-refinement"></a>
<a id="preview-an-autonomous-decision"></a>
<a id="see-a-change-through-delivery"></a>
<a id="documentation"></a>

### Run the standalone verifier

Run `python3 -B -m delivery.proof demo --state .adl/first-run` from a full
checkout with a fresh state directory. The demo checks two historical commits.
The first fails the behavior probe. The repaired revision passes it.
Read the comparison in `.adl/first-run/report.md`.

For a separate application, see the [verifier guide](docs/verifier.md).
Install with `python3 -m pip install .` in a virtual environment to use
`adl-verify verify --help` and `adl-verify report RECEIPT.json`.

## Go further

- [Run local Codex workers](docs/factory-operations.md) or [resume an interrupted delivery](docs/loop-recovery.md).
- [Replay a real upstream regression](docs/upstream-delivery.md#reproduce-the-pvlib-result) and inspect the before-and-after evidence.
- [Operate the existing policy loop](docs/ci-follow-up.md#run-the-upstream-work-loop) or try its disposable fixture with `sh scripts/demo-queue.sh`.
- [Grade and repair a candidate](docs/candidate-verification.md) and distinguish runtime checks from [impact evidence](docs/candidate-verification.md#impact-evidence-and-refinement).

ADL was previously called Delivery Proof and Autonomous Delivery Loop. The Python package remains `delivery`.
