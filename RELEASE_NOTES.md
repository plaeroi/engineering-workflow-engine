# engineering-workflow-engine v0.5.0

Experimental preview for local use. Build typed engineering workflows, validate dependencies and track execution failures in a local DAG runtime.

## Try the release

Use Python 3.14 in an activated virtual environment with uv available. Start at the root of a fresh source checkout. The commands below target the core example. See the README for additional interfaces and platform requirements.

~~~shell
uv sync --dev
uv run ewe workflow validate examples/example_b_aerospace_forces.json
~~~

## Verification

80 passed, one optional ESL case skipped. Five paired checks and five Studio tests passed separately. These results come from local Windows verification. They exclude hosted CI for this release. No physical validation or security certification is claimed.

## Operating limits and security

Registered handlers run trusted Python. Scientific operations and Studio use optional dependencies. Structural compatibility alone cannot establish physical correctness. Follow the private reporting guidance in SECURITY.md. Remove credentials, local paths and proprietary inputs from reproductions.

## Further work

Extend recovery examples for interrupted workflows.
