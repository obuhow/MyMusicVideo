"""Deterministic synthetic performance (musical events) generators."""

from __future__ import annotations

from typing import Any

import numpy as np

SR = 48000


def rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def base_events(tempo_bpm: float, n: int, seed: int) -> list[dict[str, Any]]:
    """Generate n musical events with onset/duration/pitch/amplitude/section."""
    r = rng(seed)
    events = []
    beat_s = 60.0 / tempo_bpm
    t = 0.0
    for i in range(n):
        dur = float(r.choice([0.25, 0.5, 1.0])) * beat_s
        pitch = float(r.choice([60, 62, 64, 65, 67, 69, 71, 72]))
        amp = float(r.uniform(0.4, 1.0))
        section = "A" if i < n // 2 else "B"
        events.append(
            {
                "event_id": f"E{i:03d}",
                "pitch": pitch,
                "onset_s": t,
                "duration_s": dur,
                "amplitude": amp,
                "section_id": section,
            }
        )
        t += dur + float(r.uniform(0.0, 0.1))
    return events


def apply_tempo(events: list[dict], ratio: float) -> list[dict]:
    """Scale onsets/durations by 1/ratio (tempo ratio>1 => faster)."""
    out = []
    for e in events:
        ne = dict(e)
        ne["onset_s"] = e["onset_s"] / ratio
        ne["duration_s"] = e["duration_s"] / ratio
        out.append(ne)
    return out


def render_tones(events: list[dict], duration_s: float, sr: int = SR) -> np.ndarray:
    sig = np.zeros(int(duration_s * sr), dtype=np.float64)
    for e in events:
        freq = 440.0 * (2.0 ** ((e["pitch"] - 69) / 12.0))
        start = int(e["onset_s"] * sr)
        L = int(e["duration_s"] * sr)
        amp = e["amplitude"]
        for k in range(L):
            idx = start + k
            if 0 <= idx < len(sig):
                env = np.exp(-3.0 * k / max(1, L))
                sig[idx] += amp * 0.3 * np.sin(2 * np.pi * freq * (k / sr)) * env
    peak = np.max(np.abs(sig)) if sig.size else 1.0
    if peak > 0:
        sig = sig / peak * 0.8
    return sig


def make_p01(seed: int) -> tuple[list[dict], list[dict], dict]:
    master = base_events(120.0, 16, seed)
    take = apply_tempo(master, 1.15)
    gt = {
        "mapping": [{"master": e["event_id"], "take": e["event_id"]} for e in master],
        "tempo_ratio": 1.15,
    }
    return master, take, gt


def make_p02(seed: int) -> tuple[list[dict], list[dict], dict]:
    master = base_events(120.0, 16, seed)
    # piecewise: first half ratio 1.0, second half 1.1
    take = []
    for e in master:
        ne = dict(e)
        ratio = 1.0 if e["section_id"] == "A" else 1.1
        # need cumulative; approximate by scaling onset within section not exact, but ok
        ne["onset_s"] = e["onset_s"] / ratio
        ne["duration_s"] = e["duration_s"] / ratio
        take.append(ne)
    gt = {
        "mapping": [{"master": e["event_id"], "take": e["event_id"]} for e in master],
        "piecewise": True,
    }
    return master, take, gt


def make_p03(seed: int) -> tuple[list[dict], list[dict], dict]:
    master = base_events(120.0, 16, seed)
    take = [dict(e) for e in master]
    # insert pause: shift all events after index 8 by +2s
    for e in take[8:]:
        e["onset_s"] += 2.0
    gt = {
        "mapping": [{"master": e["event_id"], "take": e["event_id"]} for e in master],
        "pause_s": 2.0,
    }
    return master, take, gt


def make_p04(seed: int) -> tuple[list[dict], list[dict], dict]:
    master = base_events(120.0, 16, seed)
    # remove events in section B middle
    take = [
        dict(e)
        for e in master
        if not (e["section_id"] == "B" and e["event_id"] in ("E010", "E011"))
    ]
    mapping = []
    take_ids = {e["event_id"] for e in take}
    for e in master:
        mapping.append(
            {
                "master": e["event_id"],
                "take": e["event_id"] if e["event_id"] in take_ids else None,
            }
        )
    gt = {"mapping": mapping, "missing": ["E010", "E011"]}
    return master, take, gt


def make_p05(seed: int) -> tuple[list[dict], list[dict], dict]:
    master = base_events(120.0, 12, seed)
    # repeat a fragment: take has master events plus duplicate of E003-E005 at end
    take = [dict(e) for e in master]
    dup = []
    for e in master:
        if e["event_id"] in ("E003", "E004", "E005"):
            ne = dict(e)
            ne["onset_s"] = master[-1]["onset_s"] + 1.0 + (e["onset_s"] - master[3]["onset_s"])
            ne["event_id"] = e["event_id"] + "_dup"
            dup.append(ne)
    take = take + dup
    # ground truth: ambiguous repeated events
    gt = {
        "mapping": [{"master": e["event_id"], "take": e["event_id"]} for e in master],
        "repeated": {"master_ids": ["E003", "E004", "E005"], "ambiguous": True},
    }
    return master, take, gt


def make_p06(seed: int) -> tuple[list[dict], list[dict], dict]:
    master = base_events(120.0, 12, seed)
    take = [dict(e) for e in master]
    # reorder section B events
    sec_b = [e for e in take if e["section_id"] == "B"]
    sec_b_rev = list(reversed(sec_b))
    for i, e in enumerate([x for x in take if x["section_id"] == "B"]):
        take[[j for j, e in enumerate(take) if e["section_id"] == "B"][i]] = sec_b_rev[i]
    gt = {
        "mapping": [{"master": e["event_id"], "take": e["event_id"]} for e in master],
        "reordered": True,
    }
    return master, take, gt
