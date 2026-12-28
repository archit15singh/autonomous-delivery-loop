# Verify a CUDA test on free Kaggle compute

Use only with explicit permission for remote execution and a reviewed public
ML or data science experiment under [Kaggle's rules](https://www.kaggle.com/discussions/product-feedback/766456).
Prefer local tests. Check upstream rules, holds and real need. Never send
private code, credentials, personal data or arbitrary issue scripts. Check
the exact public commit, install hooks, dependencies and test code first.
The private script uses the network to fetch and install that revision.
Never attach secrets. Use a clean account environment and no paid fallback.

Install the optional [Kaggle client](https://github.com/Kaggle/kaggle-cli)
in an isolated environment. Use the same Python for the commands below.

```sh
python3 -m venv .adl/kaggle
.adl/kaggle/bin/python -m pip install kaggle==2.2.6
.adl/kaggle/bin/kaggle auth login
.adl/kaggle/bin/python -B -m delivery.gpu available
```

## Run and check

Confirm the account and available free seconds. Stop on unknown quota or
capacity. Record intent and use the active campaign owner in the bound
checkout. Select CUDA-specific pytest cases with a known count. The project
must install with pip and use PyTorch. One example with explicit inputs is

```sh
.adl/kaggle/bin/python -B -m delivery.gpu submit --reviewed-public-ml \
  --repo "$repo" --revision "$sha" --test tests/test_model.py \
  --select 'cuda' --expect 3 --seconds 900
.adl/kaggle/bin/python -B -m delivery.gpu status
.adl/kaggle/bin/python -B -m delivery.gpu collect
```

Use one bounded job (60–1800 seconds) at a time. Leave time before cutoff
for queueing and collection. The worker refuses a late start. Continue
other work between polls. Collect exits 2 for incomplete work and 1 on
failure. A completed notebook can contain failed tests. Check the exact
case names, log, revision, GPU model, CUDA and PyTorch versions in the
campaign's `gpu/adl-*/` directory. Verify the tested path used CUDA.
Reject wrong hardware, wrong cases, skips and stale output. Compare base
and candidate under identical conditions. Preserve both receipts and
record external evidence separately from required upstream checks.

## Pause or recover

Pause the campaign first. Local pause cannot stop an already accepted
remote run. Use the saved `job.ref` in `gpu/current.json` to open
`https://www.kaggle.com/code/OWNER/SLUG` and stop only that job in Kaggle.
Verify cancellation or termination remotely. Report an unconfirmed stop.
The submission response supplies a kernel version, not a cancellation
session ID. Never guess an ID or delete a notebook to stop execution.

On resume, poll with the original handle. If the submit response was lost,
inspect the unique private slug and match its code and version to the saved
job. Preserve the original record. Only after operator reconciliation of a
confirmed terminal or absent run may the operator archive an unresolved
`current.json` and clear that slot. A timeout alone never permits a retry.
