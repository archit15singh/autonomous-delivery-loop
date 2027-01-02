# Verifier scope and support

`adl-verify` is a read-only interface with a version 1 contract. Run `verify`
with an operator-approved HTTPS origin or a local HTTP origin, the full
candidate revision, its deployment identifier, and the trusted CI receipt.
The receipt carries the reviewed contract hash and artifact digest.
`adl-verify report RECEIPT.json` renders stored observations. It does not
contact the target.

The operator provides the CI receipt and chooses a trusted deployment.
Identity reported by an endpoint is one part of the evidence. The hosted
and disposable runtime workflows also bind the deployed artifact upstream
of HTTP checks. Favor a disposable test service for local runs. Keep
candidate-supplied files and CI data away from credentials. Only run a
candidate with the isolation guarantees required for its trust level.

| Mode | Measured support |
| --- | --- |
| Standalone verifier | Read-only GET and JSON checks on exact deployment identities |
| Historical demo | Local Python service and exact Git revisions |
| Compose application | Reviewed single-file Python and multi-file Bottle services, including Redis readback |
| Lima | Existing isolated Mac runtime for reviewed Python services |
| kind | Disposable test cluster, with cluster-specific egress |
| Firecracker | Offline reviewed standalone Python pilot on tested Linux x86-64 |
| Canary collector | Deployment-labelled Prometheus counters, rehearsed with owned traffic |

None of these modes supplies production deployment authority or a customer
impact claim. Keep provider permissions and production approvals in your
existing delivery system. Treat missing or stale evidence as inconclusive.
See [runtime boundary measurements](product-runtime.md#measured-runtime-boundary-checks).

## Compatibility

The initial local verifier CLI is version 0.1.0. Use Python 3.11 or later
with security updates. The repository CLI, receipt formats and experimental
runtime profiles can evolve during the 0.x releases. Pin a Git revision and
retain the policy and receipts when comparing runs. Check the changelog in
Git and rerun the demo and project tests when upgrading. The repository has
no public package release or declared reuse license pending the owner's
licensing and ownership review.
