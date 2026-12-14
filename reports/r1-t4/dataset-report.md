# R1-T4-R1 — Synthetic Dataset Integrity Report

## Scope and verdict

- Base SHA: `063689860a0e76c8f3b2ba8fe51ff49dce7b706b`.
- Rejected candidate: `58745e9e3ec22a420d32615ec29540a4ebd60ae0`.
- Schema/dataset: **version 2 / `synthetic-v2`**; v1 remains as historical evidence.
- Local generation, independent validation, tests and lint: **PASS**.
- Exact-SHA branch CI is an external check and is not asserted in this static file.
- Actual fixture count: **43** per profile (not assumed to remain 42): 42 VALID and
  one evidence-based EXPECTED_FAILURE. All 22 families are covered in smoke and full.
- Generated media are excluded from Git; only manifests and sanitized reports are
  published.

The earlier acceptance report's green CI/53 tests did not establish media/GT
integrity and is superseded by the evidence below. Its findings are preserved.

## D1–D12 status and before/after evidence

| Defect | Status | Root cause and before evidence | Correction and after evidence |
|---|---|---|---|
| D1 VFR | RESOLVED | Only `stream.time_base` was set; codec default 1/24 interpreted intended ms. Probe: intended `[0,20,60]` decoded as `[0,833,2500]`. | Codec and stream TB are both 1/1000, B-frames disabled for explicit VFR. Decoded PTS are exactly `[0,20,60]`; every ID/PTS/rational time and VFR interval is checked. F07 source/proxies use the same timeline. |
| D2 repeated audio | RESOLVED | A07 returned the ordinary master and offsets without query/ranges; initial zero/silent regions could create misleading matches. | A07 has a 16,000-sample query and exact copies at smoke offsets 38,400 and 115,200 (full: 96,000 and 288,000). Direct decoded PCM equality passes for both; modified repetition becomes INVALID. No NCC/GCC-PHAT oracle. |
| D3 edit list | RESOLVED | A successful FFmpeg run emitted no fixture/manifest entry; no semantic check existed. | `F04_editlist` is always emitted. Actual `elst` entries, stream origin, decoded event windows and cut duration are verified. Smoke `elst`: dwell `(duration=12, media_time=-1)` and media `(duration=1488, media_time=0)`; full media duration 3488. Initial padding is not exposed by this ffprobe build and is recorded as null, not inferred. |
| D4 time base schema | RESOLVED | Schema 1 stored FPS such as `24/1` in `time_base`. | v2 stores intended rate `24`, intended timestamp TB `1/24`, observed stream TB `1/1000`, codec TB (or null when decoder hides it), integer PTS and rational seconds separately. |
| D5 independent validation | RESOLVED | Generic checks mostly covered dimensions/count/IDs; performance fixtures were unconditionally VALID; missing evidence could pass. | Family-specific validators check every mandatory property and hashes. VALID is denied on missing timeline, IDs, B-frame ordering, proxy maps, audio transforms/SNR, event correspondence or corruption evidence. GT is never repaired. Mutation tests pass. |
| D6 corrupted media | RESOLVED | Every input, including healthy media, received EXPECTED_FAILURE. | Exact byte mutation and bounded ffprobe decoding are required. Healthy input is INVALID. Truncated: VALID/partial, 6 frames; partial: VALID/success, 12 frames; invalid: EXPECTED_FAILURE/failure, 0 frames. Partial success is not misreported as failure. |
| D7 missing PTS | RESOLVED | Observed missing counts were embedded in GT and timestamp categories were conflated. | F05 GT contains intended source properties only. Smoke observed 9 missing packet PTS, 0 missing decoded PTS, 23 best-effort timestamps; full: 33/0/95. Reconstruction is explicitly observed, not GT substitution. |
| D8 piecewise tempo | RESOLVED | Each section was scaled from zero; boundary 3.5047539209 became 3.1861399281. | Continuous mapping: first segment ratio 1.0 ends at 3.5047539209; second starts at the same take time with ratio 1.1 and cumulative offset 0. Boundary and accumulated mappings are validated. |
| D9 B-frames | RESOLVED | Manifest requested `bf=2` without configuring codec context or proving ordering. | `max_b_frames=2` is explicit; F03 uses MP4 for observable DTS. Actual B count: smoke 1, full 16; DTS is nondecreasing, packet PTS reordering exists, decoded IDs/PTS are in presentation order. |
| D10 test quality | RESOLVED | 53 green tests missed the rejected behavior. | Nine focused tests were RED before fixes. Final 73 tests PASS, including GT/media, family coverage, mandatory evidence, healthy corruption, repeats, bad PTS/maps/manifests and reproducibility. No acceptance threshold was weakened. |
| D11 SNR | RESOLVED | `achieved_snr_db` simply repeated target (20.0 while a direct float probe measured 19.9629882511). | Target and analytic prediction are separate from full-interval, zero-lag, sample-aligned PCM16 output measurement. Smoke measured 19.9781995552 / 9.9785341648 / -0.0214661464 dB for targets 20/10/0; full: 20.0019358073 / 10.0021946723 / 0.0022064116. No clipping. |
| D12 artifacts | RESOLVED | Dataset/fixture/resource/reproducibility deliverables were absent. | This report, fixture JSON/CSV, resource JSON, reproducibility report and v2 manifest are generated from final runs. The failed pre-sanitization reproducibility result is preserved. |

## Intended versus observed highlights

| Fixture/property | Intended (construction GT) | Observed (independent decode/probe) |
|---|---|---|
| F02 first four frames | IDs 0,1,2,3; PTS 0,20,60,140 at TB 1/1000 | IDs identical; PTS 0,20,60,140; rational times 0,1/50,3/50,7/50 |
| F01 29.97 | Rate 30000/1001; timestamp TB 1001/30000; times n×1001/30000 | Stream TB 1/1000; integer PTS/rational times pass half-destination-TB quantization, max errors stored per fixture |
| F03 | Up to 2 B-frames; IDs 0..N−1 in presentation order | Smoke/full B counts 1/16; DTS decode order and decoded presentation order verified |
| F04 edit list | Requested cut 1/2 s; post-cut event times derived from source events | Parsed `elst`, origin PTS 576 at 1/48000 (0.012 s), post-decode event RMS windows and bounded cut duration verified |
| F05 | 24/96 source frames at intended 30 fps; no observed values in GT | Missing packet/decoded PTS counts 9/0 smoke and 33/0 full; best-effort counted separately |
| A07 | Exact query range [0,16000), two declared target ranges | Direct sample comparisons `[true,true]` in both profiles |
| A04 | Targets 20/10/0 dB; full sample interval, same indices | Measured values listed above; clean/residual powers positive; clipping false |
| P02 | Continuous boundary and cumulative offset 0 | All event mappings and rendered event windows verified; offset mutation is INVALID |

## Fixture validation matrix

The complete expected/GT/observed evidence for both profiles is in
`fixture-results.json`; flat measurements are in `fixture-results.csv`.

| Fixture | Smoke | Full | Mandatory evidence summary |
|---|---|---|---|
| F01_24 | VALID | VALID | frames=24; IDs+integer PTS+rational times |
| F01_25 | VALID | VALID | frames=24; IDs+integer PTS+rational times |
| F01_30 | VALID | VALID | frames=24; IDs+integer PTS+rational times |
| F01_30000_1001 | VALID | VALID | frames=24; IDs+integer PTS+rational times |
| F02_vfr | VALID | VALID | frames=24; IDs+integer PTS+rational times |
| F03_bframes | VALID | VALID | frames=24; IDs+integer PTS+rational times; B=1, DTS/PTS order |
| F04_pcm | VALID | VALID | family-specific media/data checks |
| F04_aac | VALID | VALID | family-specific media/data checks |
| F04_editlist | VALID | VALID | elst+origin+decoded events |
| F05_missing_ts | VALID | VALID | frames=24; IDs+integer PTS+rational times |
| F06_nonzero_start | VALID | VALID | frames=24; IDs+integer PTS+rational times |
| F07_source | VALID | VALID | frames=24; IDs+integer PTS+rational times |
| F07_proxy_lossless | VALID | VALID | frames=24; IDs+integer PTS+rational times; mapping entries=24 |
| F07_proxy_lossy | VALID | VALID | frames=24; IDs+integer PTS+rational times; mapping entries=24 |
| F07_proxy_cfr | VALID | VALID | frames=44; IDs+integer PTS+rational times; mapping entries=44 |
| F07_mapping | VALID | VALID | family-specific media/data checks |
| F08_truncated | VALID | VALID | frames=6; corruption+partial |
| F08_invalid | EXPECTED_FAILURE | EXPECTED_FAILURE | frames=0; corruption+failure |
| F08_partial | VALID | VALID | frames=12; corruption+success |
| A_master | VALID | VALID | family-specific media/data checks |
| A01_positive_offset | VALID | VALID | PCM transform exact |
| A02_negative_offset | VALID | VALID | PCM transform exact |
| A03_gain_0.25 | VALID | VALID | PCM transform exact |
| A03_gain_0.5 | VALID | VALID | PCM transform exact |
| A03_gain_2.0 | VALID | VALID | PCM transform exact |
| A04_noise_20db | VALID | VALID | measured SNR+clipping; PCM transform exact |
| A04_noise_10db | VALID | VALID | measured SNR+clipping; PCM transform exact |
| A04_noise_0db | VALID | VALID | measured SNR+clipping; PCM transform exact |
| A05_drift_0ppm | VALID | VALID | PCM transform exact |
| A05_drift_100ppm | VALID | VALID | PCM transform exact |
| A05_drift_-100ppm | VALID | VALID | PCM transform exact |
| A05_drift_500ppm | VALID | VALID | PCM transform exact |
| A05_drift_-500ppm | VALID | VALID | PCM transform exact |
| A06_fir | VALID | VALID | PCM transform exact |
| A07_repeated_ambiguous | VALID | VALID | direct PCM overlaps |
| A08_unrelated_a | VALID | VALID | family-specific media/data checks |
| A08_unrelated_b | VALID | VALID | family-specific media/data checks |
| P01_constant_tempo | VALID | VALID | musical events+rendered windows |
| P02_piecewise_tempo | VALID | VALID | musical events+rendered windows |
| P03_extra_pause | VALID | VALID | musical events+rendered windows |
| P04_missing | VALID | VALID | musical events+rendered windows |
| P05_repeated | VALID | VALID | musical events+rendered windows |
| P06_reordered | VALID | VALID | musical events+rendered windows |

## Negative and mutation evidence

- VFR wrong rational time and missing timeline → INVALID.
- Wrong frame ID and wrong proxy source selection → INVALID.
- Modified repeated fragment → INVALID; direct comparison, not correlation.
- Removed `F04_editlist` manifest entry → dataset INVALID.
- Healthy media declared as corrupted → INVALID, never EXPECTED_FAILURE.
- P02 altered cumulative offset → INVALID.
- Appended media bytes with unchanged manifest hash → INVALID.
- Initial reproducibility FAIL from unsanitized FFmpeg addresses was fixed and rerun.

## Limitations

- Results apply to the recorded local FFmpeg/PyAV versions in the manifest; missing
  packet PTS and B-frame counts are encoder/container behaviors, not universal counts.
- AAC `initial_padding` is null because this ffprobe does not expose it. No numeric
  priming value is claimed; priming, container edits, stream origin and decoded events
  remain separate fields.
- F05 best-effort timestamps are observations, not intended source PTS.
- Lossy proxy validation uses IDs/timestamps plus a declared pixel MAE ceiling; only
  the lossless proxy requires exact pixels.
- No synchronization, DTW, editing or other production algorithm was introduced.
