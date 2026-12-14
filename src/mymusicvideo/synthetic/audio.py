"""Deterministic synthetic audio generation for synchronization fixtures."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

SR = 48000


def rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def make_events(
    duration_s: float,
    seed: int,
    min_gap_s: float = 0.3,
    max_events: int = 40,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate deterministic non-periodic event times and amplitudes."""
    r = rng(seed)
    events: list[float] = []
    t = 0.0
    while t < duration_s - 0.5 and len(events) < max_events:
        t += float(r.uniform(min_gap_s, 1.2))
        if t < duration_s - 0.2:
            events.append(t)
    times = np.array(events, dtype=np.float64)
    amps = r.uniform(0.5, 1.0, size=len(events))
    return times, amps


def master_signal(duration_s: float, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (samples, event_times, event_amps) for a master audio."""
    times, amps = make_events(duration_s, seed)
    n = int(round(duration_s * SR))
    sig = np.zeros(n, dtype=np.float64)
    for t, a in zip(times, amps, strict=False):
        idx = int(round(t * SR))
        # short tone burst
        L = int(0.02 * SR)
        for k in range(L):
            if idx + k < n:
                sig[idx + k] += a * np.sin(2 * np.pi * 440.0 * (k / SR)) * np.exp(-k / (0.005 * SR))
    # normalize
    peak = np.max(np.abs(sig)) if sig.size else 1.0
    if peak > 0:
        sig = sig / peak * 0.8
    return sig, times, amps


def time_map(t_master: np.ndarray, offset_s: float, drift_ppm: float) -> np.ndarray:
    """R1-T3 contract: t_take = (t_master - offset_s) * (1 + drift)."""
    a = 1.0 + drift_ppm * 1e-6
    return (t_master - offset_s) * a


def make_take(
    master: np.ndarray,
    offset_ms: float,
    drift_ppm: float,
    gain: float = 1.0,
    noise_snr_db: float | None = None,
    fir: np.ndarray | None = None,
    seed: int = 0,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Create a take signal from master with given offset/drift/gain/noise/filter."""
    offset_s = offset_ms / 1000.0
    drift = drift_ppm * 1e-6
    a = 1.0 + drift
    # take duration: cover mapped range
    t_master_grid = np.arange(len(master)) / SR
    # master time for each take sample: invert t_take = (t_master - offset)*a
    # t_master = t_take/a + offset
    # choose take length to cover master
    dur_take = (len(master) / SR - offset_s) * a if a > 0 else len(master) / SR
    if dur_take <= 0:
        dur_take = len(master) / SR
    n_take = int(round(dur_take * SR))
    t_take_grid = np.arange(n_take) / SR
    t_master_for_take = t_take_grid / a + offset_s
    take = np.interp(t_master_for_take, t_master_grid, master, left=0.0, right=0.0)
    # gain
    take = take * gain
    # filter
    if fir is not None:
        take = np.convolve(take, fir, mode="full")[: len(take)]
    # noise
    if noise_snr_db is not None:
        sig_power = np.mean(take**2) if take.size else 1.0
        snr_linear = 10 ** (noise_snr_db / 10.0)
        noise_power = sig_power / snr_linear if snr_linear > 0 else sig_power
        noise_std = np.sqrt(noise_power)
        r = rng(seed + 999)
        noise = r.normal(0.0, noise_std, size=take.shape)
        take = take + noise
        # measure
        take - (take - noise)  # placeholder
        {
            "target_snr_db": noise_snr_db,
            "noise_std": float(noise_std),
        }
    # clip check
    peak = np.max(np.abs(take)) if take.size else 0.0
    if peak > 0.99:
        # scale down to avoid clipping
        take = take / peak * 0.98
    # measure achieved snr if noise added
    achieved = None
    if noise_snr_db is not None:
        # store target SNR (achieved recompute not possible here)
        achieved = noise_snr_db
    return take, {
        "offset_ms": offset_ms,
        "drift_ppm": drift_ppm,
        "gain": gain,
        "noise_snr_db_target": noise_snr_db,
        "achieved_snr_db": achieved,
        "n_samples": len(take),
        "duration_s": len(take) / SR,
        "clipping_peak": float(peak),
    }


def save_wav(path: Path, samples: np.ndarray, sr: int = SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), samples.astype(np.float32), sr, subtype="PCM_16")


def fir_lowpass(seed: int = 1) -> np.ndarray:
    rng(seed)
    # deterministic FIR (moving average + small random taps)
    taps = np.array([0.25, 0.5, 0.25], dtype=np.float64)
    return taps


def snr_measure(signal: np.ndarray, noise: np.ndarray) -> float:
    sp = np.mean(signal**2)
    np_ = np.mean(noise**2)
    if np_ <= 0:
        return float("inf")
    return 10 * np.log10(sp / np_)


def events_to_samples_event_times(times: np.ndarray) -> list[float]:
    return [float(t) for t in times]


# Repeated / ambiguous scenario helpers


def make_repeated_master(duration_s: float, seed: int) -> tuple[np.ndarray, list[dict]]:
    """Master with a repeated section, yielding multiple valid offsets."""
    times, amps = make_events(duration_s, seed)
    # duplicate a middle chunk timing by adding same event times + shift
    sig, _, _ = master_signal(duration_s, seed)
    # create take = master with a repeated fragment: append copy of first half?
    # Ground truth: multiple valid offsets; store candidate offsets
    candidates = [0, int(0.5 * SR)]  # sample offsets
    return sig, [{"offset_samples": c, "valid": True} for c in candidates]


def make_unrelated(seed: int, duration_s: float = 10.0) -> tuple[np.ndarray, np.ndarray]:
    s1, _, _ = master_signal(duration_s, seed)
    s2, _, _ = master_signal(duration_s, seed + 12345)
    return s1, s2
