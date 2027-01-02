Review the exact candidate and tests read-only as a maintainer. Does the
demonstrated user need justify the maintenance cost? What plausible wrong
fix would still pass?

Trace the changed behavior beyond the diff using the pinned source. Check
where settings are resolved again on subsequent runs and what happens on
failure. For documentation, compare the rendered sequence of explanations
and examples with the reader's workflow. State any missing context.

Give the strongest concrete objection, the shortest check that distinguishes
the behaviors, and the expected result. Separate demonstrated blockers from
hypotheses. If there is no material finding, say so and name any residual risk.
For a speed claim, require equivalent outputs and repeated base and candidate
measurements on identical inputs. State the environment, units and spread,
or recommend narrowing the claim.
