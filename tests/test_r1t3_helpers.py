"""Тесты исследовательских вспомогательных функций R1-T3.

Проверяют чистые функции из experiments/r1-t3-probes/common.py и
подключаемые модули проб. Медиа-файлы не создаются — только чистая логика.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

PROBES_DIR = Path(__file__).resolve().parents[1] / "experiments" / "r1-t3-probes"


def _load(name: str, fname: str):
    spec = importlib.util.spec_from_file_location(name, PROBES_DIR / fname)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


common = _load("r1t3_common", "common.py")
probe003 = _load("r1t3_probe003", "probe003_xcorr.py")
probe005 = _load("r1t3_probe005", "probe005_dtw.py")


# --- common.py ------------------------------------------------------------


def test_ts_to_seconds_parses_ffprobe_format():
    assert common.ts_to_seconds("0:00:01.500000") == pytest.approx(1.5)
    assert common.ts_to_seconds("1:02:03.250000") == pytest.approx(3723.25)


def test_ts_to_seconds_na():
    assert np.isnan(common.ts_to_seconds("N/A"))


def test_rescale_to_stream_tb_exact():
    # 1/6 -> 1/1000: pts=1 (1/6 c) = 166.666.. -> round 167
    assert common.rescale_to_stream_tb(1, (1, 6), (1, 1000)) == 167
    # 1/1000 -> 1/6000: pts=60 (0.06 c) = 360 единиц 1/6000
    assert common.rescale_to_stream_tb(60, (1, 1000), (1, 6000)) == 360
    # 1/6000 -> 1/1000: pts=360 = 60 единиц 1/1000 (round-trip без потерь)
    assert common.rescale_to_stream_tb(360, (1, 6000), (1, 1000)) == 60


def test_rescale_rounding_no_accumulation():
    # 1000 кадров по 1/30 c в tb 1/90000: каждый кадр ровно 3000
    outs = [common.rescale_to_stream_tb(i, (1, 30), (1, 90000)) for i in range(1000)]
    assert outs == [i * 3000 for i in range(1000)]


def test_rescale_zero_tb_raises():
    with pytest.raises(ValueError, match="zero time base"):
        common.rescale_to_stream_tb(1, (0, 1), (1, 1000))


# --- probe003: FFT cross-correlation --------------------------------------


def test_next_pow2():
    assert probe003.next_pow2(1) == 1
    assert probe003.next_pow2(1000) == 1024


def test_fft_xcorr_positive_lag():
    rng = np.random.default_rng(3)
    a = rng.standard_normal(48000)
    lag = 6576
    b = np.concatenate([np.zeros(lag), a[:-lag]])
    assert probe003.fft_xcorr_lag(a, b) == lag


def test_fft_xcorr_negative_lag():
    rng = np.random.default_rng(5)
    a = rng.standard_normal(48000)
    lag = -2000
    b = np.concatenate([a[2000:], np.zeros(2000)])
    assert probe003.fft_xcorr_lag(a, b) == lag


def test_ncc_lag_and_score_unrelated_low():
    rng = np.random.default_rng(7)
    a = rng.standard_normal(48000)
    b = rng.standard_normal(48000)
    _, score = probe003.ncc_lag_and_score(a, b)
    assert score < 0.15


def test_ncc_lag_gain_invariant():
    rng = np.random.default_rng(11)
    a = rng.standard_normal(48000)
    lag = 1000
    b = np.concatenate([np.zeros(lag), a[:-lag]])
    for gain in (0.1, 1.0, 10.0):
        lag_est, score = probe003.ncc_lag_and_score(a, b * gain)
        assert lag_est == lag
        assert score > 0.98


# --- probe005: chroma helpers ---------------------------------------------


def test_events_to_chroma_shape_and_content():
    midi = np.array([60.0, 72.0, 61.0])
    times = np.array([0.0, 0.04, 0.08])
    chroma = probe005.events_to_chroma(midi, times, frame_rate=25.0, total_s=1.0)
    assert chroma.shape == (12, 25)
    # C (60) и C (72) в pitch class 0 (кадр 0), cis (61) в класс 1 (кадр 1)
    assert chroma[0, 0] > 0.5
    assert chroma[1, 0] < 0.01
    assert chroma[1, 1] > 0.1


def test_synth_events_deterministic():
    m1, t1 = probe005.synth_events(10, 42)
    m2, t2 = probe005.synth_events(10, 42)
    np.testing.assert_array_equal(m1, m2)
    np.testing.assert_array_equal(t1, t2)


def test_rescale_negative_pts():
    assert common.rescale_to_stream_tb(-1, (1, 6), (1, 1000)) == -167


def test_rescale_non_integer_time_base():
    assert common.rescale_to_stream_tb(1, (1001, 30000), (1, 1000)) == 33


def test_audio_sample_timestamps():
    assert common.audio_sample_to_microseconds(44100, 44100) == 1_000_000
    assert common.audio_sample_to_microseconds(1, 48000) == 21
    assert common.audio_sample_to_microseconds(48000, 48000) == 1_000_000


def test_rescale_long_duration():
    pts = 60 * 60 * 90000
    assert common.rescale_to_stream_tb(pts, (1, 90000), (1, 1_000_000)) == 60 * 60 * 1_000_000


def test_rescale_explicit_rounding():
    assert common.rescale_to_stream_tb(1, (1, 4), (1, 2)) == 1
    assert common.rescale_to_stream_tb(-1, (1, 4), (1, 2)) == -1


def test_rescale_missing_timestamp():
    assert common.rescale_to_stream_tb(None, (1, 1000), (1, 1_000_000)) is None
    assert common.pts_to_microseconds(None, (1, 1000)) is None


def test_ts_to_seconds_missing():
    assert np.isnan(common.ts_to_seconds(None))
    assert np.isnan(common.ts_to_seconds("N/A"))
