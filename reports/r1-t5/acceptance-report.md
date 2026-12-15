# R1-T5 — Acceptance Report

## Task ID

R1-T5 — EXP-001 Media Timeline Integrity Specification.

## Status

PASS (local QA). Exact-SHA CI is verified externally after push and is not
asserted inside this static file.

## Base SHA / Candidate SHA

- Base: `4e39bea50e71c852c43d0209ad8949d268761fb8`
- Candidate: recorded in the chat report / CI artifact (a commit cannot contain
  its own SHA)

## Deliverables

- `docs/experiments/EXP-001-media-timeline.md` — complete experiment
  specification (specification only; EXP-001 is NOT RUN).
- `reports/r1-t5/acceptance-report.md` — this report.
- `reports/r1-t5/agent-telemetry.json` — task metadata.

## Requirement traceability

| Requirement | Where | Evidence | Status |
|---|---|---|---|
| Research questions, hypotheses, baseline, candidates, independent Ground Truth | Spec §2, §3, §5, §6, §7 | Document review | PASS |
| F01–F08 coverage with fixture-to-hypothesis matrix | Spec §4.2, §4.3 | All 19 F fixtures listed; no family excluded | PASS |
| PTS/time base, stream origin, presentation order, audio sample timeline, int64 µs | Spec §5.1–§5.5 | Document review | PASS |
| Quantization vs conversion vs frame-selection vs accumulated drift | Spec §11.1 | E1/E2/E3/E4 taxonomy with attribution rules | PASS |
| Separate proxy contracts: lossless, lossy, VFR→CFR | Spec §11.3 (A/B/C) | Invariants, GT, metrics, PASS/FAIL per mode | PASS |
| L01–L04 plan; L05–L06 preserved | Spec §15.1, §15.2 | Exclusion criteria stated; L05/L06 untouched | PASS |
| Numerical thresholds with justification; no one-frame tolerance | Spec §12.2, §12.3 | T1–T18; 1 ms rejected as a correctness threshold | PASS |
| Negative controls, mutations, oracle, reproducibility, result schema | Spec §5.6, §10, §12.5, §13.1 | 13 mutation controls; schema defined | PASS |
| Synthetic vs future real-phone validation separated | Spec §15.4 | Explicit non-generalization | PASS |
| Existing tests preserved | Test suite | 85 collected / 85 passed | PASS |

## Verification

- Baseline at base SHA (`scripts/check_baseline.py --exact`): PASS, clean tree.
- `uv run ruff check .`: PASS.
- `uv run pytest -v`: **85 passed in 57.50 s** (same count as before the task; no
  test was modified).
- Privacy audit (`scripts/privacy_audit.py --tracked`): PASS, 123 tracked files,
  0 violations. The new untracked document was additionally scanned with
  `--no-tracked`: PASS, 0 violations.
- CI: exact-SHA branch CI is checked after push; JUnit XML is kept as a CI
  artifact and is not committed.
- EXP-001 execution: NOT RUN (out of scope).

## Limitations

- The specification defines thresholds and procedures but does not prove the
  hypotheses; no numerical EXP-001 results exist.
- `F04_aac` and `F04_editlist` are conditionally excluded from GT-based metrics
  until L01/L02 are resolved with independent evidence.
- L01–L04 remain OPEN in `docs/research/open-limitations.md`; L05–L06 are
  preserved for EXP-002/EXP-003.
- The lossy proxy MAE ceiling (2.0) is calibrated from existing R1-T4
  deterministic measurements and is fixture-specific, not a general quality
  guarantee.
- Two FFmpeg generations (system 4.4.2 and PyAV bundled 8.x) are a controlled
  variable; results must not be merged across paths.

## Agent telemetry

See `reports/r1-t5/agent-telemetry.json`.
