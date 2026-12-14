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
    boundary = next(e["onset_s"] for e in master if e["section_id"] == "B")
    master_end = max(e["onset_s"] + e["duration_s"] for e in master)
    ratios = [1.0, 1.1]
    take_boundary = boundary / ratios[0]
    take_end = take_boundary + (master_end - boundary) / ratios[1]
    segments = [
        {
            "segment_index": 0,
            "master_start_s": 0.0,
            "master_end_s": boundary,
            "take_start_s": 0.0,
            "take_end_s": take_boundary,
            "tempo_ratio": ratios[0],
            "cumulative_offset_s": 0.0,
        },
        {
            "segment_index": 1,
            "master_start_s": boundary,
            "master_end_s": master_end,
            "take_start_s": take_boundary,
            "take_end_s": take_end,
            "tempo_ratio": ratios[1],
            "cumulative_offset_s": take_boundary - boundary,
        },
    ]

    def map_time(t: float, segment: dict) -> float:
        return segment["take_start_s"] + (t - segment["master_start_s"]) / segment["tempo_ratio"]

    take = []
    correspondence = []
    for event in master:
        segment = segments[0] if event["section_id"] == "A" else segments[1]
        if not (
            segment["master_start_s"] <= event["onset_s"]
            and event["onset_s"] + event["duration_s"] <= segment["master_end_s"] + 1e-12
        ):
            raise ValueError("P02 event crosses a tempo segment boundary")
        transformed = dict(event)
        transformed["onset_s"] = map_time(event["onset_s"], segment)
        transformed["duration_s"] = event["duration_s"] / segment["tempo_ratio"]
        take.append(transformed)
        correspondence.append(
            {
                "event_id": event["event_id"],
                "segment_index": segment["segment_index"],
                "master_onset_s": event["onset_s"],
                "take_onset_s": transformed["onset_s"],
            }
        )
    gt = {
        "mapping": [{"master": e["event_id"], "take": e["event_id"]} for e in master],
        "piecewise": True,
        "continuity": "continuous",
        "segments": segments,
        "event_correspondence": correspondence,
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
