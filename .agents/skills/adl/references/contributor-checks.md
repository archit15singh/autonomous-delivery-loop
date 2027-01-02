# Before committing or contacting maintainers

## Find the applicable contribution rules before implementation

Resolve the contribution guide and PR template independently. If the target
lacks either, check the owner's public `.github` repository for the missing
type in `.github/`, the root and `docs/`. A project file takes precedence
for its own type. Follow [GitHub's default community file rules](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/creating-a-default-community-health-file).
Save the effective source links and revisions with the proposal. Recheck
inherited guidance before publication even if the project base is unchanged.
Keep personal attestations with the contributor.

When qualifying a lead, record the applicable rule in its existing
`coverage.json` entry. For example, a project may allow generated code and
require a human to write the summary.

```json
{
  "contribution_policy": {
    "source": "https://github.com/example/project/blob/main/CONTRIBUTING.md",
    "checked_at": "2027-01-01T12:00:00Z",
    "requirements": {"code": "allowed", "pr_description": "human_required"}
  }
}
```

Use `code`, `pr_description`, `comments`, `certification` and `disclosure` as
applicable. Record `allowed`, `no_rule` (checked and silent), `human_required`,
`prohibited`, `required` or `unknown`. Omit unrelated actions. Keep source
links for any exceptions and the responsible person in the proposal.
For missing legacy notes, check the source on next use. Unreadable rules
stay unknown. Recheck the specific rule before acting, including manual CLI
commands. Refresh changed notes before delegation or a write. Respect any
stricter gate or hold. Leave human-only prose entirely to the contributor.
Required disclosure or certification goes to the owner for resolution.
No note grants permission. Continue permitted local work independently.

## Check the fork before an expensive build

When the connection has rejected workflow writes, compare the existing fork's
default branch with the intended upstream base. Include inherited changes
even for a docs-only patch. Compare the Git tree entries under
`.github/workflows` by path and blob ID if a file listing is incomplete.
A new or changed workflow missing at that path on every fork branch is a
publication risk. Record the revisions and evidence, prefer work with a clear
path to publication and recheck when the fork or permissions change. An
incomplete comparison leaves permission unknown. Never test access by pushing,
modify workflows to avoid the restriction or automatically retry a rejected push.

## Identity before the first commit

Read the coverage entry and the target base's contribution guide, standalone
agreements, PR template, CI workflows and scripts they invoke. Check author and
committer requirements separately from verified signatures, DCO trailers and
CLAs. Inspect the effective identity in the worktree with `git var GIT_AUTHOR_IDENT`
and `git var GIT_COMMITTER_IDENT`, including intended command overrides. Compare
privately. Record requirements, evidence URL, base, outcome and next owner in
`coverage.json` under `identity_check`. Never copy personal addresses to the ledger.

If the selected author address conflicts with project rules, continue local tests
and defer committing until an authorized public address is available. Preserve the
privacy default elsewhere. A GitHub settings change does not change Git history
or authorize disclosure, signing, certification or a history rewrite. Before
pushing, check every outgoing commit against the current rules, including older
commits on an updated PR. Recheck on base, identity or policy changes.

## Before any outreach

Read the live discussion, body, requested reviewers, recent contacts, cooldowns
and coverage entry. Store maintainer instructions with their source URL, date,
scope and condition for revisiting. Preserve them across cursor updates and
campaign transfers. Apply the same rules to direct CLI writes and batch sends.

- For a workflow hold, verify the provider, head, run, jobs and outstanding
  author work. Read CI policy and comparable recent PRs. A held run alone
  calls for monitoring. Request approval only with evidence the project welcomes
  a request now. Set `ci_requests` to `welcome` only with that evidence in
  `ci_guidance` including an HTTPS source. Use `maintainer_managed` when the
  project controls timing. Missing or conflicting guidance means wait for CI.
  Recheck the evidence immediately before sending. Never disguise a CI request
  as a review request.
- For broader opt-outs, record `no_ping` as a list of logins, or ["*"] for
  repository-wide unsolicited outreach. Keep narrower preferences scoped to
  the relevant action. Do not redirect a refused request to another contact.
- Send only if the reader gains a result, answer or concrete decision to make.
  Use one or two sentences, one relevant link and at most one ask. Answer
  technical feedback in the original thread where possible. Keep required
  disclosures. Skip automatic status echoes, repeat pings and extra issue
  comments that merely announce a linked PR. Record why silence is appropriate
  and what would change that decision.

[Tesseract #4832](https://github.com/tesseract-ocr/tesseract/pull/4832)
illustrates both checks. The author workflow flagged numeric noreply addresses.
The maintainer wanted to choose CI timing. A name change or a signature alone
would address neither concern.
