# R1-T4-R1 — Reproducibility Report

## Verdict

Local reproducibility: **PASS** for two independent generation runs of each profile,
seed 42. All generated media, per-fixture JSON and aggregate manifests were compared
by SHA256. Generated media are not published.

## Commands

```bash
uv run python -m mymusicvideo.synthetic generate --family all --profile smoke --seed 42 --output <smoke-a>
uv run python -m mymusicvideo.synthetic generate --family all --profile smoke --seed 42 --output <smoke-b>
uv run python -m mymusicvideo.synthetic generate --family all --profile full --seed 42 --output <full-a>
uv run python -m mymusicvideo.synthetic generate --family all --profile full --seed 42 --output <full-b>
uv run python -m mymusicvideo.synthetic validate --input <run-directory>
```

All four independent CLI validation runs passed with 43 fixtures and 22/22 families.
Each profile has 42 VALID fixtures and one EXPECTED_FAILURE (`F08_invalid`, verified
invalid bytes and actual decode failure). No fixture is INVALID.

## Content identity

| Profile | Compared files/run | Run A content SHA256 | Run B content SHA256 | Result |
|---|---:|---|---|---|
| smoke | 101 | `cb28e68db9567f1a5189ff4723a6cea9118f0d4286a3b3037c43b660720f4329` | `cb28e68db9567f1a5189ff4723a6cea9118f0d4286a3b3037c43b660720f4329` | PASS |
| full | 101 | `240a73d98cdbf07d27564de099135947039b20601ea13d0485f359da1edc4e88` | `240a73d98cdbf07d27564de099135947039b20601ea13d0485f359da1edc4e88` | PASS |

Content SHA256 is SHA256 of the sorted relative-path → file-SHA256 mapping. The
`differences` arrays are empty. Manifest SHA256 values are recorded in
`resource-results.json`.

## Runtime and resources

| Run | Wall time | User CPU s | System CPU s | Max RSS KiB | Total bytes | Exit |
|---|---:|---:|---:|---:|---:|---:|
| smoke-a | 0:35.55 | 19.62 | 9.54 | 135548 | 17433327 | 0 |
| smoke-b | 0:18.30 | 13.26 | 5.78 | 134508 | 17433327 | 0 |
| full-a | 0:27.04 | 25.32 | 10.62 | 260772 | 32307677 | 0 |
| full-b | 0:27.76 | 25.64 | 10.82 | 260080 | 32307677 | 0 |

Measurements are from `/usr/bin/time -v`; they are not estimates. The first smoke
run was slower than the second; both are reported without aggregation.

## Preserved negative result

The first two-run comparison was **FAIL** for `F08_partial` and `F08_truncated`
JSON (and therefore the aggregate manifest): media bytes were identical, but FFmpeg
diagnostics contained process-specific memory addresses. The addresses are now
replaced by `<address>`, which also improves privacy. All four final runs were then
repeated from clean output directories; the table above is the post-fix result.

## Regression checks

- Baseline at previous candidate: 53 tests passed, but nine new integrity tests
  failed (RED).
- Final: **73 tests passed in 45.82 s**; Ruff PASS.
- Tests include deterministic media comparison, incorrect timestamps and proxy
  mappings, missing Ground Truth, absent manifest entries, direct repeated-audio
  mutation, healthy-media corruption rejection, P02 continuity mutation and measured
  SNR/clipping.
