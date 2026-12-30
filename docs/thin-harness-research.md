# A smaller ADL loop

Implemented for managed campaigns. Existing campaign permissions stay unchanged.

## What the sources support

- [Garry Tan’s essay](https://github.com/garrytan/gbrain/blob/baf3517868e5833ff8c1ff82d30d26877c1f1326/docs/ethos/THIN_HARNESS_FAT_SKILLS.md) separates procedures that require judgment from operations that give the same answer on the same inputs. A reusable skill describes how to decide. The caller supplies the goal and current facts.
- The [Agent Skills specification](https://agentskills.io/specification) supports progressive disclosure. A short skill can point to detailed examples, scripts and references that load only when relevant.
- [Anthropic’s guidance](https://www.anthropic.com/research/building-effective-agents) recommends starting with a simple architecture and measuring whether additional orchestration helps. Agents should check results against the environment.

## Managed campaign

Use the existing Codex loop with the [ADL skill](../.agents/skills/adl/SKILL.md). Keep repo-specific examples on demand. Let the model judge which feedback matters, whether another PR already solves an issue, and which contribution to advance next. Replace the [fixed queue tiers](../delivery/upstream_queue.py) and [once-daily intake prompt](../delivery/upstream_brief.py) as selection rules. Preserve actual project limits.

1. Read changed GitHub facts and unresolved actions. Reconcile uncertain writes before retrying.
2. Pick a useful action. If a PR needs the author’s certification, surface it once and keep working on independent items. If no existing PR can advance, look for uncovered issues.
3. Reproduce, patch and test. Before a write, require the [existing controls](autonomous-campaign.md) for ownership, scope, holds, cooldowns, exact revisions, evidence and supervision.
4. Verify the remote result and save a receipt. Repeat while eligible work remains. Otherwise let the observer wake Codex on relevant changes or the next required check.

Replay the same frozen observations through both approaches. Check for missed requests, duplicate actions, stale revisions and needless wakeups. A replay can test choices. Only subsequent GitHub outcomes can establish an improvement in merge rate.

## Decision flow

```mermaid
flowchart TD
  A[Resume or meaningful change] --> B[Check ownership and cutoff, reconcile receipts]
  B --> C{What can we advance?}
  C -->|Existing PR| D[Read the thread and identify the actual blocker]
  C -->|New issue| E[Check project rules, claims and competing fixes]
  E -->|Uncovered| F[Reproduce and verify on exact revisions]
  E -->|Covered| H[Record evidence and revisit trigger]
  D -->|Code change| F
  D -->|Decision needed| I[Group pending decisions for the user]
  F --> G{Write permitted and evidence current?}
  G -->|Yes| J[Act once and verify on GitHub]
  G -->|Needs supervision| I
  G -->|Stale or held| H
  I --> H
  J --> H
  H --> C
  C -->|Nothing actionable| K[One observer waits for a change or due check]
  K --> A
```

Pause, lost ownership and cutoff override every branch. Keep the existing shutdown and cutoff audit procedures. A quiet scan updates freshness without asking the model to explain the same wait. Preserve disk checks and owned scratch receipts. Treat uncertain writes as unresolved until reconciled. Do not automatically retry a policy refusal.

## Acceptance examples from the campaign

- Cedar #2766 stays visible with the author as next owner even at rank 36. Approval does not imply DCO certification.
- Herdr #710 stays deferred while #715 covers the issue. Reconsider if the competing fix closes without resolving it.
- An independent second issue discovered on the same day can be considered. An unrelated waiting PR does not suppress it.
- A changed head invalidates prior verification. A changed queue score alone does not trigger a full investigation.


## Offline verification

Run `python3 -B scripts/replay-adl.py "$state"` on a private campaign directory with queue history. This compares local investigation eligibility on the same historical rows. It excludes later feedback, deferrals and permissions. A new option is a lead to evaluate. It supplies no evidence of publishability or eventual acceptance.

For a complete pass, use a disposable copy of matching inputs and the time of its checkpoint. Compare pending work, supervision and coverage against the original brief. Keep the live pointer, owner and automation untouched. Never import a simulated receipt into a campaign.
