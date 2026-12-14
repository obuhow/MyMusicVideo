# R1-T4 — Acceptance Report

> Historical candidate only: superseded by `dataset-report.md` (R1-T4-R1). The
> candidate at 58745e9 was not accepted; the 53-test/green-CI claims below did not
> establish Ground Truth/media integrity and are preserved as audit history.

- Task: R1-T4 Reproducible synthetic media datasets
- Status: PASS
- Branch: feat/r1-t4-synthetic-dataset
- Base SHA: 063689860a0e76c8f3b2ba8fe51ff49dce7b706b

## Verification

- uv run ruff check .: PASS
- uv run pytest -q: 53 passed
- Smoke generation: 42 fixtures, statuses VALID=39, EXPECTED_FAILURE=3
- Reproducibility: identical SHA256 across two runs (PASS)
- Full profile generation: 15.1s, 29 MiB

## Privacy

No personal paths, hostnames, PIDs or secrets in published artifacts.