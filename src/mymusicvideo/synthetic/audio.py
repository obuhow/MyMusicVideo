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
    clean_power = np.mean(take**2) if take.size else 1.0
    analytically_predicted = None
    if noise_snr_db is not None:
        snr_linear = 10 ** (noise_snr_db / 10.0)
        noise_power = clean_power / snr_linear if snr_linear > 0 else clean_power
        noise_std = np.sqrt(noise_power)
        r = rng(seed + 999)
        noise = r.normal(0.0, noise_std, size=take.shape)
        take = take + noise
        # This is the analytic construction target P_clean / P_noise, not a
        # measurement of the generated or serialized output.
        analytically_predicted = 10.0 * np.log10(clean_power / noise_power)
    pre_clipping_peak = float(np.max(np.abs(take))) if take.size else 0.0
    clipping_applied = pre_clipping_peak > 0.99
    if clipping_applied:
        take = take / pre_clipping_peak * 0.98
    output_peak = float(np.max(np.abs(take))) if take.size else 0.0
    return take, {
        "offset_ms": offset_ms,
        "drift_ppm": drift_ppm,
        "gain": gain,
        "noise_snr_db_target": noise_snr_db,
        "analytically_predicted_snr_db": analytically_predicted,
        "n_samples": len(take),
        "duration_s": len(take) / SR,
        "pre_clipping_peak": pre_clipping_peak,
        "clipping_applied": clipping_applied,
        "output_peak": output_peak,
    }


def save_wav(path: Path, samples: np.ndarray, sr: int = SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), samples.astype(np.float32), sr, subtype="PCM_16")


def load_wav(path: Path) -> tuple[np.ndarray, int]:
    samples, sample_rate = sf.read(str(path), dtype="float64")
    return samples, int(sample_rate)


def fir_lowpass(seed: int = 1) -> np.ndarray:
    # deterministic FIR (moving average)
    taps = np.array([0.25, 0.5, 0.25], dtype=np.float64)
    return taps


def snr_measure(signal: np.ndarray, noise: np.ndarray) -> float:
    sp = np.mean(signal**2)
    np_ = np.mean(noise**2)
    if np_ <= 0:
        return float("inf")
    return 10 * np.log10(sp / np_)


def measure_output_snr(
    clean_reference: np.ndarray,
    generated_output: np.ndarray,
    start: int = 0,
    end: int | None = None,
) -> dict[str, float | int | bool]:
    """Measure SNR on an explicit, sample-aligned interval of actual output."""
    if clean_reference.shape != generated_output.shape:
        raise ValueError("clean reference and generated output shapes differ")
    stop = len(clean_reference) if end is None else end
    if not 0 <= start < stop <= len(clean_reference):
        raise ValueError("invalid SNR measurement interval")
    clean = np.asarray(clean_reference[start:stop], dtype=np.float64)
    output = np.asarray(generated_output[start:stop], dtype=np.float64)
    residual = output - clean
    clean_power = float(np.mean(clean**2))
    residual_power = float(np.mean(residual**2))
    measured = (
        float("inf") if residual_power == 0 else 10.0 * np.log10(clean_power / residual_power)
    )
    peak = float(np.max(np.abs(output))) if output.size else 0.0
    return {
        "interval_start_sample": start,
        "interval_end_sample": stop,
        "alignment": "same sample indices; no lag estimation",
        "clean_power": clean_power,
        "residual_power": residual_power,
        "measured_snr_db": float(measured),
        "output_peak": peak,
        "clipping_detected": peak >= 1.0,
    }


def events_to_samples_event_times(times: np.ndarray) -> list[float]:
    return [float(t) for t in times]


# Repeated / ambiguous scenario helpers


def make_repeated_fragments(
    duration_s: float, seed: int
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Construct one query and two exact copies at declared sample offsets."""
    n = int(round(duration_s * SR))
    query_length = min(SR // 3, n // 6)
    if query_length < 128:
        raise ValueError("duration is too short for repeated audio")
    r = rng(seed + 707)
    query = np.clip(r.normal(0.0, 0.2, query_length), -0.8, 0.8)
    repeated = r.normal(0.0, 0.03, n)
    offsets = [n // 5, (3 * n) // 5]
    valid_offsets = []
    for offset in offsets:
        repeated[offset : offset + query_length] = query
        valid_offsets.append(
            {
                "offset_samples": offset,
                "valid": True,
                "target_range": {"start": offset, "end": offset + query_length},
            }
        )
    ground_truth = {
        "sample_rate": SR,
        "query_range": {"start": 0, "end": query_length},
        "valid_offsets": valid_offsets,
        "ambiguous": True,
        "comparison": "exact PCM sample equality on the declared query/target overlap",
    }
    return query, repeated, ground_truth


def make_repeated_master(duration_s: float, seed: int) -> tuple[np.ndarray, list[dict]]:
    """Backward-compatible wrapper returning the repeated signal and offsets."""
    _query, repeated, ground_truth = make_repeated_fragments(duration_s, seed)
    return repeated, ground_truth["valid_offsets"]


def make_unrelated(seed: int, duration_s: float = 10.0) -> tuple[np.ndarray, np.ndarray]:
    s1, _, _ = master_signal(duration_s, seed)
    s2, _, _ = master_signal(duration_s, seed + 12345)
    return s1, s2
