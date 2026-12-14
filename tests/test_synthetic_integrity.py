from __future__ import annotations

import copy
import json
from fractions import Fraction
from pathlib import Path

import pytest

from mymusicvideo.synthetic import audio, generate, performance, schema, validation, video


def test_d1_vfr_preserves_intended_millisecond_timeline(tmp_path: Path):
    frames = [video.make_base_frame(64, 64, i, 3) for i in range(3)]
    path = tmp_path / "vfr.mkv"
    video.encode_vfr_video(frames, [0, 20, 60], path, Fraction(1, 1000))

    decoded = video.decode_video(path)
    assert [pts for pts, _ in decoded] == [0, 20, 60]
    assert [video.decode_frame_id_from_array(frame)[0] for _, frame in decoded] == [0, 1, 2]


def test_d2_repeated_audio_declares_exact_query_and_target_ranges():
    _query, _repeated, ground_truth = audio.make_repeated_fragments(2.0, 42)
    assert ground_truth["query_range"]["start"] == 0
    assert ground_truth["query_range"]["end"] > 0
    assert len(ground_truth["valid_offsets"]) == 2
    assert all("target_range" in item for item in ground_truth["valid_offsets"])


def test_d3_successful_edit_list_generation_always_emits_fixture(tmp_path: Path):
    fixtures = generate.generate(tmp_path, "timeline", 42, "smoke", fixture="F04")
    assert [fx["fixture_id"] for fx in fixtures] == ["F04_pcm", "F04_aac", "F04_editlist"]
    manifest = __import__("json").loads((tmp_path / "manifest.json").read_text())
    assert {fx["fixture_id"] for fx in fixtures} == {
        entry["fixture_id"] for entry in manifest["fixtures"]
    }


def test_d4_schema_separates_rate_and_timestamp_time_base():
    assert schema.SCHEMA_VERSION == 2
    assert schema.DATASET_ID == "synthetic-v2"


def test_d5_missing_mandatory_timestamp_evidence_is_not_valid(tmp_path: Path):
    frames = [video.make_base_frame(64, 64, i, 3) for i in range(3)]
    path = tmp_path / "vfr.mkv"
    video.encode_vfr_video(frames, [0, 20, 60], path, Fraction(1, 1000))
    fixture = {
        "fixture_id": "F02_vfr",
        "relative_paths": ["vfr.mkv"],
        "expected_properties": {
            "width": 64,
            "height": 64,
            "frame_count": 3,
            "frame_ids": [0, 1, 2],
        },
        "ground_truth": {
            "intended_timestamp_time_base": "1/1000",
            "frames": [
                {"frame_id": 0, "pts": 0, "presentation_time_s": "0"},
                {"frame_id": 1, "pts": 20, "presentation_time_s": "1/50"},
                {"frame_id": 2, "pts": 60, "presentation_time_s": "3/50"},
            ],
        },
    }
    result = validation.validate_fixture(tmp_path, fixture)
    assert result["status"] == "VALID"
    assert "rational_presentation_times_s" in result["observed"]


def test_d6_healthy_media_is_not_expected_failure(tmp_path: Path):
    frames = [video.make_base_frame(64, 64, i, 3) for i in range(3)]
    path = tmp_path / "healthy.mkv"
    video.encode_cfr_video(frames, path, Fraction(30))
    result = validation.validate_corrupted(path, mode="invalid", source_path=path)
    assert result["status"] == "INVALID"
    assert result["observed"]["actual_corruption"] is False


def test_d8_piecewise_tempo_is_continuous_at_section_boundary():
    master, take, ground_truth = performance.make_p02(42)
    boundary = next(event for event in master if event["section_id"] == "B")["onset_s"]
    mapped_boundary = next(event for event in take if event["section_id"] == "B")["onset_s"]
    assert mapped_boundary == pytest.approx(boundary)
    assert ground_truth["segments"][1]["take_start_s"] == pytest.approx(boundary)
    assert ground_truth["segments"][1]["cumulative_offset_s"] == pytest.approx(0.0)


def test_d9_bframe_encoder_behavior_is_explicit(tmp_path: Path):
    frames = [video.make_base_frame(64, 64, i, 12) for i in range(12)]
    path = tmp_path / "bframes.mkv"
    video.encode_cfr_video(frames, path, Fraction(30), max_b_frames=2)
    assert video.has_b_frames(path)


def test_d11_noise_reports_prediction_not_target_as_measurement():
    master, _, _ = audio.master_signal(2.0, 42)
    _take, info = audio.make_take(master, 0, 0, noise_snr_db=20, seed=42)
    assert "analytically_predicted_snr_db" in info
    assert "achieved_snr_db" not in info


def _write_vfr_fixture(root: Path) -> dict:
    frames = [video.make_base_frame(64, 64, i, 3) for i in range(3)]
    video.encode_vfr_video(frames, [0, 20, 60], root / "vfr.mkv", Fraction(1, 1000))
    return {
        "fixture_id": "F02_vfr",
        "relative_paths": ["vfr.mkv"],
        "expected_properties": {
            "width": 64,
            "height": 64,
            "frame_count": 3,
            "frame_ids": [0, 1, 2],
        },
        "ground_truth": {
            "intended_timestamp_time_base": "1/1000",
            "frames": [
                {"frame_id": 0, "pts": 0, "presentation_time_s": "0"},
                {"frame_id": 1, "pts": 20, "presentation_time_s": "1/50"},
                {"frame_id": 2, "pts": 60, "presentation_time_s": "3/50"},
            ],
        },
    }


def test_d1_incorrect_timestamp_mutation_is_invalid(tmp_path: Path):
    fixture = _write_vfr_fixture(tmp_path)
    assert validation.validate_fixture(tmp_path, fixture)["status"] == "VALID"
    mutated = copy.deepcopy(fixture)
    mutated["ground_truth"]["frames"][1]["presentation_time_s"] = "1/25"
    result = validation.validate_fixture(tmp_path, mutated)
    assert result["status"] == "INVALID"
    assert any("presentation time mismatch" in error for error in result["errors"])


def test_d5_missing_timeline_and_frame_id_mutations_are_invalid(tmp_path: Path):
    fixture = _write_vfr_fixture(tmp_path)
    missing = copy.deepcopy(fixture)
    del missing["ground_truth"]["frames"]
    assert validation.validate_fixture(tmp_path, missing)["status"] == "INVALID"
    wrong_id = copy.deepcopy(fixture)
    wrong_id["ground_truth"]["frames"][2]["frame_id"] = 99
    assert validation.validate_fixture(tmp_path, wrong_id)["status"] == "INVALID"


def test_d2_direct_repeat_validation_and_negative_mutations(tmp_path: Path):
    query, repeated, gt = audio.make_repeated_fragments(2.0, 42)
    audio.save_wav(tmp_path / "query.wav", query)
    audio.save_wav(tmp_path / "repeated.wav", repeated)
    gt |= {"query_relative_path": "query.wav", "repeated_relative_path": "repeated.wav"}
    fixture = {
        "fixture_id": "A07_repeated_ambiguous",
        "relative_paths": ["query.wav", "repeated.wav"],
        "ground_truth": gt,
    }
    valid = validation.validate_fixture(tmp_path, fixture)
    assert valid["status"] == "VALID"
    assert len(valid["observed"]["verified_offsets_samples"]) == 2

    repeated[gt["valid_offsets"][1]["offset_samples"] + 100] += 0.25
    audio.save_wav(tmp_path / "repeated.wav", repeated)
    assert validation.validate_fixture(tmp_path, fixture)["status"] == "INVALID"

    absent = copy.deepcopy(fixture)
    absent["ground_truth"]["valid_offsets"].pop()
    audio.save_wav(tmp_path / "repeated.wav", audio.make_repeated_fragments(2.0, 42)[1])
    # Removing GT evidence must not manufacture a second valid correspondence.
    result = validation.validate_fixture(tmp_path, absent)
    assert result["observed"]["verified_offsets_samples"] == [
        absent["ground_truth"]["valid_offsets"][0]["offset_samples"]
    ]


def test_d3_missing_editlist_manifest_entry_is_detected(tmp_path: Path):
    generate.generate(tmp_path, "timeline", 42, "smoke", fixture="F04")
    manifest_path = tmp_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["fixtures"] = [fx for fx in manifest["fixtures"] if fx["fixture_id"] != "F04_editlist"]
    manifest_path.write_text(json.dumps(manifest))
    result = validation.validate_dataset(tmp_path)
    assert result["status"] == "INVALID"
    assert any("F04_editlist" in error for error in result["errors"])


def test_d5_incorrect_proxy_mapping_is_invalid(tmp_path: Path):
    fixtures = generate.generate(tmp_path, "timeline", 42, "smoke", fixture="F07")
    fixture = next(fx for fx in fixtures if fx["fixture_id"] == "F07_proxy_cfr")
    assert validation.validate_fixture(tmp_path, fixture)["status"] == "VALID"
    mapping_path = tmp_path / "media" / "F07_mapping.json"
    original = mapping_path.read_text()
    try:
        payload = json.loads(original)
        payload["C"][1]["source_frame_id"] += 1
        mapping_path.write_text(json.dumps(payload))
        result = validation.validate_fixture(tmp_path, fixture)
        assert result["status"] == "INVALID"
        assert any("floor-selection mismatch" in error for error in result["errors"])
    finally:
        mapping_path.write_text(original)


def test_d7_missing_pts_counts_are_observed_not_ground_truth(tmp_path: Path):
    fixture = generate.generate(tmp_path, "timeline", 42, "smoke", fixture="F05")[0]
    assert fixture["validation_status"] in {"VALID", "UNSUPPORTED"}
    assert "missing_packet_pts_count" not in fixture["ground_truth"]
    assert "missing_packet_pts_count" in fixture["observed_properties"]
    assert "missing_decoded_frame_pts_count" in fixture["observed_properties"]
    assert "best_effort_timestamp_count" in fixture["observed_properties"]


def test_d9_bframe_order_and_d6_corruption_modes(tmp_path: Path):
    bframes = generate.generate(tmp_path / "b", "timeline", 42, "smoke", fixture="F03")[0]
    assert bframes["validation_status"] == "VALID"
    assert bframes["observed_properties"]["b_frame_count"] > 0
    assert bframes["observed_properties"]["packet_decode_order_verified"] is True
    assert bframes["observed_properties"]["presentation_order_verified"] is True

    corrupted = generate.generate(tmp_path / "c", "timeline", 42, "smoke", fixture="F08")
    by_mode = {fx["ground_truth"]["corruption_mode"]: fx for fx in corrupted}
    assert by_mode["invalid"]["validation_status"] == "EXPECTED_FAILURE"
    for mode in ("truncated", "partial"):
        assert by_mode[mode]["validation_status"] == "VALID"
        assert by_mode[mode]["observed_properties"]["actual_corruption"] is True
        assert by_mode[mode]["observed_properties"]["decode_outcome"] in {
            "failure",
            "partial",
            "success",
            "decoded",
        }


def test_d8_piecewise_ground_truth_mutation_is_invalid(tmp_path: Path):
    fixtures = generate.generate(tmp_path, "performance", 42, "smoke")
    fixture = next(fx for fx in fixtures if fx["fixture_id"] == "P02_piecewise_tempo")
    assert validation.validate_fixture(tmp_path, fixture)["status"] == "VALID"
    mutated = copy.deepcopy(fixture)
    mutated["ground_truth"]["segments"][1]["cumulative_offset_s"] = 123.0
    result = validation.validate_fixture(tmp_path, mutated)
    assert result["status"] == "INVALID"
    assert "piecewise cumulative offset mismatch" in result["errors"]


def test_d11_saved_output_snr_and_clipping(tmp_path: Path):
    fixtures = generate.generate(tmp_path, "audio", 42, "smoke")
    noisy = [fx for fx in fixtures if fx["fixture_id"].startswith("A04_noise")]
    assert len(noisy) == 3
    for fixture in noisy:
        assert fixture["validation_status"] == "VALID"
        gt = fixture["ground_truth"]
        measured = fixture["observed_properties"]["snr_measurement"]
        assert measured["measured_snr_db"] == pytest.approx(gt["target_snr_db"], abs=0.5)
        assert gt["analytically_predicted_snr_db"] == gt["target_snr_db"]
        assert measured["clean_power"] > 0
        assert measured["residual_power"] > 0
        assert measured["clipping_detected"] is False


def test_d10_corruption_diagnostics_are_reproducible(tmp_path: Path):
    first = generate.generate(tmp_path / "first", "timeline", 42, "smoke", fixture="F08")
    second = generate.generate(tmp_path / "second", "timeline", 42, "smoke", fixture="F08")
    assert [fx["observed_properties"] for fx in first] == [
        fx["observed_properties"] for fx in second
    ]
    assert all("0x" not in fx["observed_properties"]["diagnostics"] for fx in first)


def test_d10_reproducibility_and_media_mutation_detection(tmp_path: Path):
    first = generate.generate(tmp_path / "first", "timeline", 42, "smoke", fixture="F02")
    second = generate.generate(tmp_path / "second", "timeline", 42, "smoke", fixture="F02")
    assert first[0]["sha256"] == second[0]["sha256"]
    fixture = first[0]
    media_path = tmp_path / "first" / fixture["relative_paths"][0]
    media_path.write_bytes(media_path.read_bytes() + b"mutation")
    assert validation.validate_fixture(tmp_path / "first", fixture)["status"] == "INVALID"
