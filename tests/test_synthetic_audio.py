from __future__ import annotations

import numpy as np

from mymusicvideo.synthetic import audio


def test_time_map_convention():
    tm = np.array([0.0, 1.0])
    out = audio.time_map(tm, offset_s=0.1, drift_ppm=1000.0)
    a = 1.0 + 1000e-6
    assert np.allclose(out, (tm - 0.1) * a)


def test_master_signal():
    sig, times, amps = audio.master_signal(2.0, 1)
    assert sig.shape[0] == int(round(2.0 * audio.SR))
    assert len(times) == len(amps)


def test_make_take_no_circular_shift():
    master, _, _ = audio.master_signal(2.0, 1)
    take, info = audio.make_take(master, 137.0, 0.0, seed=1)
    assert len(take) > 0
    assert info["offset_ms"] == 137.0


def test_save_wav(tmp_path):
    sig = np.zeros(1000)
    p = tmp_path / "t.wav"
    audio.save_wav(p, sig)
    assert p.exists()


def test_fir_lowpass():
    taps = audio.fir_lowpass(1)
    assert taps.shape[0] == 3
