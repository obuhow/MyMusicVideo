import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "dataset_revalidation.py"


def load_module():
    spec = importlib.util.spec_from_file_location("dataset_revalidation", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_privacy_audit():
    spec = importlib.util.spec_from_file_location(
        "privacy_audit", REPO_ROOT / "scripts" / "privacy_audit.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dr = load_module()


# ---------------------------------------------------------------------------
# SHA256 map comparisons
# ---------------------------------------------------------------------------


def test_compare_sha_maps_identical():
    reference = {"media/a.mkv": "aa", "media/b.wav": "bb"}
    result = dr.compare_sha_maps(reference, dict(reference))
    assert result["byte_compatible"] is True
    assert result["matched_entries"] == 2
    assert result["mismatched"] == []


def test_compare_sha_maps_mismatch_is_reported_per_path():
    result = dr.compare_sha_maps(
        {"media/a.mkv": "aa", "media/b.wav": "bb"},
        {"media/a.mkv": "aa", "media/b.wav": "cc"},
    )
    assert result["byte_compatible"] is False
    assert result["mismatched_count"] == 1
    assert result["mismatched"][0]["relative_path"] == "media/b.wav"
    assert result["mismatched"][0]["reference"] == "bb"
    assert result["mismatched"][0]["candidate"] == "cc"


def test_compare_sha_maps_missing_and_extra():
    result = dr.compare_sha_maps({"a": "1"}, {"b": "1"})
    assert result["byte_compatible"] is False
    assert result["missing_in_candidate"] == ["a"]
    assert result["extra_in_candidate"] == ["b"]


def test_compare_run_maps_detects_differences():
    run_a = {"files_sha256": {"x": "1", "y": "2"}, "content_sha256": "c1"}
    run_b = {"files_sha256": {"x": "1", "y": "3"}, "content_sha256": "c2"}
    result = dr.compare_run_maps(run_a, run_b)
    assert result["identical"] is False
    assert [entry["relative_path"] for entry in result["differences"]] == ["y"]


def test_compare_run_maps_identical():
    run = {"files_sha256": {"x": "1"}, "content_sha256": "c1"}
    result = dr.compare_run_maps(run, dict(run))
    assert result["identical"] is True
    assert result["differences"] == []


def test_canonical_content_sha_is_order_independent():
    first = dr.canonical_content_sha({"b": "2", "a": "1"})
    second = dr.canonical_content_sha({"a": "1", "b": "2"})
    assert first == second
    assert first != dr.canonical_content_sha({"a": "1", "b": "3"})


def test_file_sha_map_and_media_map(tmp_path):
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "a.bin").write_bytes(b"abc")
    (tmp_path / "manifest.json").write_text("{}")
    mapping = dr.file_sha_map(tmp_path)
    assert set(mapping) == {"media/a.bin", "manifest.json"}
    manifest = {"media_index": [{"relative_path": "media/a.bin", "sha256": mapping["media/a.bin"]}]}
    assert dr.media_sha_map(manifest) == {"media/a.bin": mapping["media/a.bin"]}


# ---------------------------------------------------------------------------
# Sanitization and parsing
# ---------------------------------------------------------------------------


def test_sanitize_text_removes_user_paths():
    text = "open /home/alice/projects/x and /Users/bob/y failed"
    cleaned = dr.sanitize_text(text)
    assert "/home/alice" not in cleaned
    assert "/Users/bob" not in cleaned
    assert "<home>" in cleaned


def test_sanitize_text_applies_explicit_replacements():
    cleaned = dr.sanitize_text("output in /tmp/abc/run", (("/tmp/abc", "<work-dir>"),))
    assert cleaned == "output in <work-dir>/run"


def test_parse_time_v_extracts_measurements():
    text = (
        "User time (seconds): 19.62\n"
        "System time (seconds): 9.54\n"
        "Percent of CPU this job got: 81%\n"
        "Elapsed (wall clock) time (h:mm:ss or m:ss): 0:35.55\n"
        "Maximum resident set size (kbytes): 135548\n"
        "Exit status: 0\n"
    )
    parsed = dr.parse_time_v(text)
    assert parsed["user_cpu_seconds"] == pytest.approx(19.62)
    assert parsed["system_cpu_seconds"] == pytest.approx(9.54)
    assert parsed["percent_cpu"] == pytest.approx(81.0)
    assert parsed["wall_seconds"] == pytest.approx(35.55)
    assert parsed["max_rss_kib"] == 135548
    assert parsed["exit_status"] == 0


def test_parse_time_v_handles_hours():
    parsed = dr.parse_time_v("Elapsed (wall clock) time (h:mm:ss or m:ss): 1:02:03\n")
    assert parsed["wall_seconds"] == pytest.approx(3723.0)


def test_parse_time_v_missing_fields_are_absent():
    assert dr.parse_time_v("garbage") == {}


# ---------------------------------------------------------------------------
# Bounded subprocess execution
# ---------------------------------------------------------------------------


def test_run_measured_success(tmp_path):
    record = dr.run_measured(
        [sys.executable, "-c", "print('ok')"], "echo", tmp_path / "echo.log", 30
    )
    assert record["returncode"] == 0
    assert record["timed_out"] is False
    assert record["timeout_seconds"] == 30
    assert record["wall_seconds"] is not None
    assert "log_tail" not in record


def test_run_measured_failure_records_sanitized_tail(tmp_path):
    code = "import sys; print('bad /home/alice/private'); sys.exit(3)"
    record = dr.run_measured([sys.executable, "-c", code], "fail", tmp_path / "fail.log", 30)
    assert record["returncode"] == 3
    assert "bad" in record["log_tail"]
    assert "/home/alice" not in record["log_tail"]


def test_run_measured_timeout_kills_process(tmp_path):
    record = dr.run_measured(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        "sleep",
        tmp_path / "sleep.log",
        1,
    )
    assert record["timed_out"] is True
    assert record["returncode"] == 124


# ---------------------------------------------------------------------------
# Semantic summaries
# ---------------------------------------------------------------------------


def _manifest(statuses):
    return {
        "fixtures": [
            {"fixture_id": fixture_id, "validation_status": status}
            for fixture_id, status in statuses
        ]
    }


def _all_fixture_ids():
    ids = [f"F{index:02d}_x" for index in range(1, 9)]
    ids += [f"A{index:02d}_x" for index in range(1, 9)]
    ids += [f"P{index:02d}_x" for index in range(1, 7)]
    # 22 families, 43 fixtures: extra entries reuse existing family prefixes.
    ids += [f"F{index:02d}_extra" for index in range(1, 9)]
    ids += [f"A{index:02d}_extra" for index in range(1, 9)]
    ids += ["P01_extra", "P02_extra", "P03_extra", "P04_extra", "P05_extra"]
    assert len(ids) == 43
    return ids


def test_semantic_summary_accepts_expected_shape():
    ids = _all_fixture_ids()
    statuses = [(fixture_id, "VALID") for fixture_id in ids[:-1]]
    statuses.append((ids[-1], "EXPECTED_FAILURE"))
    summary = dr.semantic_summary(_manifest(statuses), {"returncode": 0})
    assert summary["fixture_count"] == 43
    assert summary["family_count"] == 22
    assert summary["passed"] is True
    assert summary["expected_failure_fixture_ids"] == [ids[-1]]


def test_semantic_summary_rejects_invalid_fixture():
    ids = _all_fixture_ids()
    statuses = [(fixture_id, "VALID") for fixture_id in ids[:-1]]
    statuses.append((ids[-1], "INVALID"))
    summary = dr.semantic_summary(_manifest(statuses), {"returncode": 0})
    assert summary["passed"] is False
    assert summary["checks"]["invalid_0"] is False


def test_semantic_summary_rejects_missing_family():
    ids = [fixture_id for fixture_id in _all_fixture_ids() if not fixture_id.startswith("F01")]
    statuses = [(fixture_id, "VALID") for fixture_id in ids[:-1]]
    statuses.append((ids[-1], "EXPECTED_FAILURE"))
    summary = dr.semantic_summary(_manifest(statuses), {"returncode": 0})
    assert summary["passed"] is False
    assert summary["checks"]["families_22_all_required"] is False
    assert summary["missing_families"] == ["F01"]


def test_semantic_summary_requires_validate_exit_zero():
    ids = _all_fixture_ids()
    statuses = [(fixture_id, "VALID") for fixture_id in ids[:-1]]
    statuses.append((ids[-1], "EXPECTED_FAILURE"))
    summary = dr.semantic_summary(_manifest(statuses), {"returncode": 1})
    assert summary["passed"] is False


# ---------------------------------------------------------------------------
# MAE calibration
# ---------------------------------------------------------------------------


def test_mae_summary_between_thresholds():
    summary = dr.mae_summary([1.2, 1.353, 0.9])
    assert summary["max"] == pytest.approx(1.353)
    assert summary["validator_pass"] is True
    assert summary["exp001_pass"] is True


def test_mae_summary_distinguishes_thresholds():
    summary = dr.mae_summary([1.2, 3.5])
    assert summary["validator_threshold"] == 40.0
    assert summary["exp001_threshold"] == 2.0
    assert summary["validator_pass"] is True
    assert summary["exp001_pass"] is False
    assert summary["margin_to_exp001"] == pytest.approx(-1.5)


def test_mae_summary_exceeds_validator_threshold():
    summary = dr.mae_summary([41.0])
    assert summary["validator_pass"] is False
    assert summary["exp001_pass"] is False


def test_mae_summary_empty_is_not_a_pass():
    summary = dr.mae_summary(None)
    assert summary["count"] == 0
    assert summary["validator_pass"] is None
    assert summary["exp001_pass"] is None


# ---------------------------------------------------------------------------
# Focus evidence
# ---------------------------------------------------------------------------


def _fixture(fixture_id, status="VALID", observed=None, ground_truth=None, sha=None):
    return {
        "fixture_id": fixture_id,
        "validation_status": status,
        "observed_properties": observed or {},
        "ground_truth": ground_truth or {},
        "sha256": sha or {},
    }


def _focus_fixtures():
    return [
        _fixture(
            "F02_vfr",
            observed={
                "integer_pts": [0, 20, 60],
                "rational_presentation_times_s": ["0", "1/50", "3/50"],
                "vfr_intervals_s": ["1/50", "1/25"],
                "decoded_frame_count": 3,
            },
        ),
        _fixture(
            "F03_bframes",
            observed={
                "b_frame_count": 2,
                "packet_decode_order_verified": True,
                "presentation_order_verified": True,
                "packet_dts": [-1, 0, 1],
                "packet_pts": [0, 2, 1],
                "decoded_frame_ids": [0, 1, 2],
            },
        ),
        _fixture(
            "F05_missing_ts",
            observed={
                "missing_packet_pts_count": 9,
                "missing_decoded_frame_pts_count": 0,
                "best_effort_timestamp_count": 23,
                "integer_pts": [1, 2, 3],
                "packet_pts_semantics": "container packet timestamps",
                "decoded_pts_semantics": "decoded frame PTS",
                "reconstructed_timestamp_semantics": "best effort; observed",
            },
            ground_truth={"intended_frame_rate": "30"},
        ),
        _fixture(
            "F07_source",
            sha={"media/F07_source_vfr.mkv": "src"},
            observed={"decoded_frame_count": 2, "proxy_mapping_entry_count": 2},
        ),
        _fixture(
            "F07_proxy_lossless",
            sha={"media/F07_proxy_lossless.mkv": "src"},
            observed={
                "decoded_frame_count": 2,
                "proxy_mapping_entry_count": 2,
                "lossless_pixel_frame_matches": [True, True],
            },
        ),
        _fixture(
            "F07_proxy_lossy",
            observed={
                "decoded_frame_count": 2,
                "proxy_mapping_entry_count": 2,
                "proxy_mean_absolute_pixel_error": [1.1, 1.3],
            },
        ),
        _fixture(
            "F07_proxy_cfr",
            observed={
                "decoded_frame_count": 3,
                "proxy_mapping_entry_count": 3,
                "decoded_frame_ids": [0, 1, 1],
            },
        ),
    ]


def test_focus_evidence_and_checks_pass_healthy_fixtures():
    evidence = dr.focus_evidence(_focus_fixtures())
    assert evidence["F02_vfr"]["is_vfr"] is True
    assert evidence["F02_vfr"]["rational_times_match_pts_at_1_1000"] is True
    assert evidence["F03_bframes"]["packet_pts_reordered"] is True
    assert evidence["F05_missing_ts"]["ground_truth_has_no_per_frame_times"] is True
    assert evidence["F07_proxy_lossy"]["validator_pass"] is True
    assert evidence["F07_proxy_lossless_sha_equals_source"] is True
    checks = dr.focus_checks(evidence)
    assert all(entry["passed"] for entry in checks.values()), checks


def test_focus_checks_detect_wrong_rational_time():
    fixtures = _focus_fixtures()
    fixtures[0]["observed_properties"]["rational_presentation_times_s"][1] = "1/49"
    evidence = dr.focus_evidence(fixtures)
    assert evidence["F02_vfr"]["rational_times_match_pts_at_1_1000"] is False
    assert dr.focus_checks(evidence)["F02"]["passed"] is False


def test_focus_checks_detect_missing_b_frames():
    fixtures = _focus_fixtures()
    fixtures[1]["observed_properties"]["b_frame_count"] = 0
    evidence = dr.focus_evidence(fixtures)
    assert dr.focus_checks(evidence)["F03"]["passed"] is False


def test_focus_checks_detect_gt_substitution_for_f05():
    fixtures = _focus_fixtures()
    fixtures[2]["ground_truth"]["frames"] = [{"frame_id": 0, "pts": 1}]
    evidence = dr.focus_evidence(fixtures)
    assert evidence["F05_missing_ts"]["ground_truth_has_no_per_frame_times"] is False
    assert dr.focus_checks(evidence)["F05"]["passed"] is False


def test_focus_checks_detect_high_mae():
    fixtures = _focus_fixtures()
    fixtures[5]["observed_properties"]["proxy_mean_absolute_pixel_error"] = [1.0, 41.0]
    evidence = dr.focus_evidence(fixtures)
    assert evidence["F07_proxy_lossy"]["validator_pass"] is False
    assert dr.focus_checks(evidence)["F07"]["passed"] is False


# ---------------------------------------------------------------------------
# Historical comparison classification
# ---------------------------------------------------------------------------


def test_focus_comparison_separates_semantic_and_calibration():
    historical = {
        "statuses": {"F02_vfr": "VALID"},
        "F02_vfr": {"integer_pts_strictly_increasing": True, "decoded_frame_count": 24},
    }
    current = {
        "statuses": {"F02_vfr": "VALID"},
        "F02_vfr": {"integer_pts_strictly_increasing": True, "decoded_frame_count": 23},
    }
    result = dr.focus_comparison(historical, current)
    assert result["F02_vfr"]["semantic_compatible"] is True
    assert result["F02_vfr"]["calibration_compatible"] is False
    assert result["historical_semantic_compatibility"] is True
    assert result["historical_calibration_compatibility"] is False
    assert result["F02_vfr"]["fields"]["decoded_frame_count"]["class"] == "calibration"
    assert (
        result["F02_vfr"]["fields"]["integer_pts_strictly_increasing"]["class"] == "semantic"
    )


def test_focus_comparison_detects_status_change():
    result = dr.focus_comparison({"statuses": {"F02_vfr": "VALID"}},
                                 {"statuses": {"F02_vfr": "INVALID"}})
    assert result["statuses"]["equal"] is False
    assert result["historical_semantic_compatibility"] is False


# ---------------------------------------------------------------------------
# Aggregation and artifacts (no media generation)
# ---------------------------------------------------------------------------


def _fake_run(label, fixtures, media_map, content_sha, tool_versions):
    return {
        "label": label,
        "directory_label": label,
        "profile": label.split("-")[0],
        "run": label.split("-")[1],
        "generate": {"returncode": 0, "timed_out": False, "max_rss_mib": 200.0,
                     "wall_seconds": 30.0, "user_cpu_seconds": 20.0,
                     "system_cpu_seconds": 8.0},
        "validate": {"returncode": 0, "timed_out": False, "max_rss_mib": 150.0,
                     "wall_seconds": 10.0},
        "files_sha256": {"manifest.json": content_sha, **{
            f"media/{key.split('media/')[-1]}": value for key, value in media_map.items()
        }},
        "media_sha256": media_map,
        "content_sha256": content_sha,
        "file_count": len(media_map) + 1,
        "media_count": len(media_map),
        "total_bytes": 1234,
        "manifest_tool_versions": tool_versions,
        "semantic": dr.semantic_summary({"fixtures": fixtures}, {"returncode": 0}),
        "fixtures": fixtures,
        "peak_rss_mib": 200.0,
        "disk_free_bytes_before": 10**10,
        "disk_free_bytes_after": 10**10,
    }


def _fake_runs():
    smoke_manifest = dr.json.loads(
        (REPO_ROOT / dr.HISTORICAL_SMOKE_MANIFEST).read_text()
    )
    smoke_fixtures = smoke_manifest["fixtures"]
    smoke_media = dr.media_sha_map(smoke_manifest)
    full_fixtures = dr._historical_full_fixtures()
    full_media = dr._historical_media_map(full_fixtures)
    tools = smoke_manifest["tool_versions"]
    runs = {}
    for profile, fixtures, media in (
        ("smoke", smoke_fixtures, smoke_media),
        ("full", full_fixtures, full_media),
    ):
        for label in ("a", "b"):
            runs[f"{profile}-{label}"] = _fake_run(
                f"{profile}-{label}", fixtures, media, f"content-{profile}", tools
            )
    return runs


def _fake_environment():
    return {
        "schema_version": 1,
        "task": dr.TASK_ID,
        "os": {"system": "Linux", "release": "test", "machine": "x86_64"},
        "cpu_count": 4,
        "mem_total_bytes": 8 * 1024**3,
        "disk_free_bytes": 10**10,
        "python": "3.10.12",
        "libraries": {
            "numpy": None,
            "scipy": None,
            "soundfile": None,
            "av": None,
            "psutil": None,
        },
        "tools": {"ffmpeg": "4.4.2", "ffprobe": "4.4.2"},
        "git": {"sha": "a" * 40, "branch": "feat/test"},
        "ci": {
            "github_workflow": None,
            "github_run_id": None,
            "github_run_attempt": None,
            "github_sha": None,
            "github_ref_name": None,
            "runner_os": None,
            "runner_arch": None,
            "image_os": None,
            "image_version": None,
        },
    }


def test_assemble_result_passes_on_historical_evidence():
    result = dr.assemble_result(_fake_runs(), _fake_environment(), 600)
    failed = [check["name"] for check in result["checks"] if not check["passed"]]
    assert result["gates_passed"] is True, failed
    assert result["reproducibility"]["smoke"]["identical"] is True
    assert result["reproducibility"]["full"]["identical"] is True
    smoke_hist = result["historical_comparisons"]["smoke_vs_historical_manifest"]
    full_hist = result["historical_comparisons"]["full_vs_historical_full_evidence"]
    assert smoke_hist["comparison"]["byte_compatible"] is True
    assert full_hist["comparison"]["byte_compatible"] is True
    assert smoke_hist["classification"] == "historical_byte_compatible"
    assert result["mae"]["validator_passed"] is True
    assert result["mae"]["exp001_passed"] is True
    assert result["f04_preserved"] is True


def test_assemble_result_fails_when_run_b_diverges():
    runs = _fake_runs()
    runs["smoke-b"]["files_sha256"]["media/F02_vfr.mkv"] = "diverged"
    runs["smoke-b"]["content_sha256"] = "diverged-content"
    result = dr.assemble_result(runs, _fake_environment(), 600)
    assert result["gates_passed"] is False
    assert result["reproducibility"]["smoke"]["identical"] is False
    assert any(
        not check["passed"] and "reproducibility" in check["name"]
        for check in result["checks"]
    )


def test_assemble_result_fails_on_invalid_fixture():
    runs = _fake_runs()
    fixture = next(f for f in runs["full-a"]["fixtures"] if f["fixture_id"] == "F02_vfr")
    fixture["validation_status"] = "INVALID"
    for label in ("full-a", "full-b"):
        runs[label]["semantic"] = dr.semantic_summary(
            {"fixtures": runs[label]["fixtures"]}, {"returncode": 0}
        )
    result = dr.assemble_result(runs, _fake_environment(), 600)
    assert result["gates_passed"] is False
    assert result["runs"]["full-a"]["semantic"]["checks"]["invalid_0"] is False


def test_assemble_result_flags_exp001_mae_without_failing_gate():
    runs = _fake_runs()
    fixture = next(
        f for f in runs["smoke-a"]["fixtures"] if f["fixture_id"] == "F07_proxy_lossy"
    )
    fixture["observed_properties"]["proxy_mean_absolute_pixel_error"] = [1.0, 3.5]
    result = dr.assemble_result(runs, _fake_environment(), 600)
    assert result["mae"]["validator_passed"] is True
    assert result["mae"]["exp001_passed"] is False
    assert result["mae"]["exp001_finding"]["status"] == "FAIL"
    # The accepted EXP-001 threshold is reported, not enforced as a gate.
    assert result["gates_passed"] is True


def test_report_and_artifacts_are_written(tmp_path):
    runs = _fake_runs()
    runs["smoke-a"]["generate"]["returncode"] = 3
    runs["smoke-a"]["generate"]["log_tail"] = (
        "private " + "unix:path=/run/user/4242/bus UID=4242 PID=91"
    )
    result = dr.assemble_result(runs, _fake_environment(), 600)
    dr.write_junit(tmp_path / "junit.xml", result["checks"], 12.0)
    dr.write_report(tmp_path / "revalidation-report.md", result)
    dr.write_artifacts(tmp_path, result, runs, 600)
    for name in (
        "junit.xml",
        "revalidation-report.md",
        "revalidation-report.json",
        "sha256-maps.json",
        "fixture-results.json",
        "resource-measurements.json",
        "tool-versions.json",
    ):
        assert (tmp_path / name).is_file(), name
    for name in ("revalidation-report.json", "resource-measurements.json"):
        artifact_text = (tmp_path / name).read_text(encoding="utf-8")
        assert "unix:path" not in artifact_text
        assert "4242" not in artifact_text
    report_data = dr.json.loads((tmp_path / "revalidation-report.json").read_text())
    published_generate = report_data["runs"]["smoke-a"]["generate"]
    assert published_generate["returncode"] == 3
    assert published_generate["wall_seconds"] == 30.0
    assert published_generate["failure_category"] == "subprocess_nonzero_exit"
    assert "log_tail" not in published_generate
    measurements = dr.json.loads((tmp_path / "resource-measurements.json").read_text())
    assert "log_tail" not in measurements["runs"]["smoke-a"]["generate"]
    audit = load_privacy_audit().audit_publication(tmp_path)
    assert audit["status"] == "PASS", json.dumps(audit)
    report = (tmp_path / "revalidation-report.md").read_text()
    for heading in (
        "Semantic validation",
        "Current reproducibility",
        "Historical evidence comparison",
        "F02/F03/F05/F07",
        "Lossy proxy MAE calibration",
        "L01-L06",
        "Resource measurements",
        "Tool versions",
    ):
        assert heading in report, heading
    # No generated media is written to the artifact directory.
    assert not any(tmp_path.rglob("*.mkv"))
    assert not any(tmp_path.rglob("*.wav"))



def test_dry_run_prints_plan_without_generating_media(capsys, tmp_path):
    code = dr.main(
        [
            "--work-dir",
            str(tmp_path / "work"),
            "--report-dir",
            str(tmp_path / "reports"),
            "--dry-run",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "smoke-a" in out and "full-b" in out
    assert not (tmp_path / "work").exists()


def test_rejects_non_pinned_seed(tmp_path):
    code = dr.main(
        [
            "--work-dir",
            str(tmp_path / "work"),
            "--report-dir",
            str(tmp_path / "reports"),
            "--seed",
            "7",
            "--dry-run",
        ]
    )
    assert code == 2


def test_junit_is_written_with_failures(tmp_path):
    checks = [
        {"name": "ok", "passed": True, "details": {}},
        {"name": "bad", "passed": False, "message": "boom", "details": {"x": 1}},
    ]
    path = tmp_path / "junit.xml"
    dr.write_junit(path, checks, 1.5)
    text = path.read_text()
    assert 'tests="2"' in text
    assert 'failures="1"' in text
    assert "boom" in text
