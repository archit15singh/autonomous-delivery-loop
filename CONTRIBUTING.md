# Contributing to ADL

Start by checking for an existing issue or fix. Describe a concrete problem,
the command that reproduces it, and what should happen. Keep test inputs and
evidence free of credentials, personal data, and employer-confidential details.
Discuss changes that alter public interfaces, verifier authority or release
policy before implementation.

From the project root, run `python3 -B -m unittest discover -s tests` and, for
verifier changes, the [named-greeting demo](README.md#run-the-standalone-verifier). Include the
reviewed base and candidate revisions, a before/after result, regression
coverage and relevant limits. Give the operator the exact proposed public
action and content before the factory publishes, comments, merges or deploys.
