# Cache identity and Studio corrections

Operation bytecode does not identify captured closure cells, default arguments, bound/callable state. Such handlers now have registration-lifetime identity in cache/recovery fingerprints. Persistent caching excludes unverifiable captured state. Cache format 1.1.0 invalidates old cache keys. Plain stateless functions retain stable implementation-derived identity. Handlers declared pure/deterministic must keep captured state unchanged during registration lifetime.

The regression suite demonstrates independent closures, defaults and callable instances sharing a cache without result contamination, and verifies repeated calls can still hit their own cache. Unverifiable defaults cannot claim persistent identity. This deliberately trades cross-registration cache reuse for correctness; the callable API and workflow schema are unchanged.

Studio CSS imports precede Tailwind directives. A packaged favicon and its explicit route remove the actual missing-resource error caught by the full browser flow. The browser test includes the failed resource URL in diagnostics. Built static assets are tracked by this repository and regenerated for the checked-in Studio.

Validation: full Python suite, lint/format/mypy, frontend tests/build, and real browser execution through all nine workspaces. No dimensional proof is claimed without a live ESL provider. No remote/distributed recovery guarantee is implied.
