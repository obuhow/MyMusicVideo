# R1-FINAL-GATE-C-R4 — Acceptance Scope

## Outcome

Hosted publication of optional JUnit XML has been removed. This change does not
repair or claim to repair the previously observed XML encoding defect.

The existing local-only `scripts/qa.py` JUnit output is retained. Historical
reports and CI evidence are unchanged.

## Intentionally removed regression coverage

These tests exercised XML publication functionality that this change removes:

- `tests/test_sanitize_ci_artifact.py`: XML sanitization, XML encoding/structure
  handling, and preservation of JUnit result semantics.
- JUnit parsing/privacy assertions in `tests/test_privacy_audit.py`.
- `write_junit` output assertions in `tests/test_dataset_revalidation.py`.

They are not replaced with another XML encoder, parser, sanitizer, or reporting
format. The strict publication audit rejects XML instead.

## Preserved and added regression coverage

- `tests/test_ci_workflows.py` verifies Ruff, the full project pytest command,
  the separate complete Resource Guard pytest command, smoke generation and
  validation, tracked-file privacy audit, test-failure propagation, suppressed
  raw pytest stdout/stderr, and absence of hosted JUnit uploads.
- `tests/test_privacy_audit.py` verifies the exact six-file scientific bundle,
  rejects standalone XML and unexpected bundle entries, and retains JSON and
  Markdown schema/privacy checks.
- `tests/test_dataset_revalidation.py` verifies scientific reports are written,
  retain their Gate C checks and required evidence, and omit `junit.xml`.

Scientific fixture/validation semantics, Ground Truth, hashes, reproducibility,
calibration, resource measurements, historical comparisons, thresholds and
limitations are unchanged.

## Execution evidence

The full project and Resource Guard suites were not run locally: Resource Guard
preflight denied admission due to memory and swap. The three focused affected
project test modules passed (79 tests). Exact-SHA hosted CI execution and
artifact inspection are reported separately; this source-scope note makes no
full-suite runtime PASS claim.
