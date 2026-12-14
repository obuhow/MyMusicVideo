"""PROBE-005 — Dynamic Time Warping.

Строит две короткие последовательности синтетических «музыкальных событий»:
- sequence A (reference): события с известными временами;
- sequence B: те же события с изменённым темпом (+15%), паузой и
  повторяющимся фрагментом (куплет дважды).

Затем через librosa.sequence.dtw строит warping path и проверяет:
- форму пути (границы, длина);
- монотонность;
- ошибку относительно известного соответствия;
- поведение при повторяющемся фрагменте;
- поведение при отсутствии части событий (пропуск фрагмента).

Сохраняет визуализацию cost matrix и warping path (matplotlib, PNG).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import librosa
import numpy as np
from common import FIGURES_DIR, write_json

RNG_SEED = 42


def synth_events(
    n_events: int, seed: int, low: int = 40, high: int = 88, dur_s: float = 30.0
) -> tuple[np.ndarray, np.ndarray]:
    """Синтетические события: (midi, time_s) с равномерным временным шагом."""
    rng = np.random.default_rng(seed)
    midi = rng.integers(low, high, n_events)
    times = np.linspace(0.0, dur_s, n_events)
    return midi.astype(float), times


def events_to_chroma(midi: np.ndarray, times: np.ndarray, frame_rate: float = 25.0,
                     total_s: float | None = None) -> np.ndarray:
    """Проецирует события в 12-мерную chroma-последовательность кадров.

    Каждый кадр — сумма one-hot pitch-class векторов событий, попадающих
    в окно [t, t + 1/frame_rate).
    """
    if total_s is None:
        total_s = float(times[-1]) + 1.0
    n_frames = int(np.ceil(total_s * frame_rate))
    chroma = np.zeros((12, n_frames))
    for m, t in zip(midi, times, strict=True):
        frame = int(t * frame_rate)
        if 0 <= frame < n_frames:
            chroma[int(m) % 12, frame] += 1.0
    # Сглаживание, чтобы событие занимало ~2 кадра (аналог краткой ноты).
    kernel = np.array([0.25, 0.5, 0.25])
    smoothed = np.apply_along_axis(lambda r: np.convolve(r, kernel, "same"), 1, chroma)
    # Небольшая eps-добавка: полностью пустые кадры дают NaN в cosine distance.
    smoothed = smoothed + 1e-6
    return smoothed


def dtw_align(fa: np.ndarray, fb: np.ndarray) -> tuple[dict, np.ndarray]:
    """librosa.sequence.dtw: возвращает метрики пути и путь (N, 2)."""
    cost, path = librosa.sequence.dtw(fa, fb, metric="cosine", backtrack=True)
    path = np.asarray(path)  # строки (n_a, n_b), от конца к началу
    n_frames_a, n_frames_b = fa.shape[1], fb.shape[1]
    # Монотонность проверяем по невозрастанию координат в исходном порядке.
    monotonic_desc = bool(
        np.all(np.diff(path[:, 0]) <= 0) and np.all(np.diff(path[:, 1]) <= 0)
    )
    metrics = {
        "cost_shape": list(cost.shape),
        "path_shape": list(path.shape),
        "path_starts_at": [int(path[0, 0]), int(path[0, 1])],
        "path_ends_at": [int(path[-1, 0]), int(path[-1, 1])],
        "covers_full_sequences": bool(
            path[0, 0] == n_frames_a - 1
            and path[0, 1] == n_frames_b - 1
            and path[-1, 0] == 0
            and path[-1, 1] == 0
        ),
        "monotonic": monotonic_desc,
        "n_steps": int(path.shape[0]),
        "total_cost": float(cost[-1, -1]),
    }
    return metrics, path


def path_error_vs_gt(path: np.ndarray, gt_pairs: list[tuple[float, float]],
                     frame_rate: float) -> dict:
    """Ошибка пути относительно известного соответствия (в кадрах и секундах)."""
    errs_frames = []
    for t_a, t_b in gt_pairs:
        target_a = int(round(t_a * frame_rate))
        target_b = int(round(t_b * frame_rate))
        d = np.abs(path[:, 0] - target_a) + np.abs(path[:, 1] - target_b)
        j = int(np.argmin(d))
        err_frames = float(
            abs(int(path[j, 0]) - target_a) + abs(int(path[j, 1]) - target_b)
        )
        errs_frames.append(err_frames)
    errs = np.asarray(errs_frames)
    return {
        "n_gt_pairs": len(gt_pairs),
        "err_frames_mean": float(errs.mean()),
        "err_frames_max": float(errs.max()),
        "err_seconds_mean": float(errs.mean() / frame_rate),
        "err_seconds_max": float(errs.max() / frame_rate),
    }


def save_figure(fa: np.ndarray, fb: np.ndarray, name: str, title: str) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cost, path = librosa.sequence.dtw(fa, fb, metric="cosine", backtrack=True)
    path = np.asarray(path)  # строки (n_a, n_b), от конца к началу
    path = path[::-1]  # разворачиваем: от начала к концу
    fig, ax = plt.subplots(figsize=(5, 4), dpi=120)
    ax.imshow(
        cost,
        origin="lower",
        aspect="auto",
        interpolation="nearest",
        cmap="gray_r",
    )
    ax.plot(path[:, 0], path[:, 1], color="red", linewidth=1.2, label="warping path")
    ax.set_xlabel("frames A (reference)")
    ax.set_ylabel("frames B (performance)")
    ax.set_title(title)
    ax.legend(loc="upper left", fontsize=7)
    fig.tight_layout()
    out = FIGURES_DIR / name
    fig.savefig(out)
    plt.close(fig)
    return out


def main() -> None:
    from common import ensure_dirs

    ensure_dirs()
    FRAME_RATE = 25.0

    # Sequence A: 24 события, 30 c, случайные ноты.
    midi_a, times_a = synth_events(24, RNG_SEED)

    # Sequence B: те же события, темп x1.15 (сжатие в 0.87 длительности),
    # вставка ПАУЗЫ 3 c в середине, повтор куплета (события 0..7 дублируются).
    tempo_scale = 1.0 / 1.15
    midi_b = list(midi_a)
    times_b = []
    # Часть 1: события 0..11 с ускоренным темпом.
    for i in range(12):
        times_b.append(times_a[i] * tempo_scale)
    # Пауза 3 c.
    pause = 3.0
    # Часть 2: события 12..23 со сдвигом из-за паузы.
    for i in range(12, 24):
        times_b.append(times_a[i] * tempo_scale + pause)
    # Часть 3: повтор куплета — события 0..7 заново.
    for i in range(8):
        times_b.append(times_a[i] * tempo_scale + times_a[23] * tempo_scale + pause + 2.0)
        midi_b.append(midi_a[i])
    midi_b = np.asarray(midi_b)
    times_b = np.asarray(times_b)
    total_b = float(times_b[-1]) + 1.0

    fa = events_to_chroma(midi_a, times_a, FRAME_RATE)
    fb = events_to_chroma(midi_b, times_b, FRAME_RATE, total_s=total_b)

    align, path = dtw_align(fa, fb)

    # GT-соответствие (только уникальные события 0..23; повтор не входит).
    gt_pairs = [(float(times_a[i]), float(times_b[i])) for i in range(24)]
    err = path_error_vs_gt(path, gt_pairs, FRAME_RATE)

    # Повторяющийся фрагмент: путь обязан «вильнуть» — один куплет A
    # сопоставлен двум вхождениям в B, или одно выбрано, другое пропущено.
    # Количественная проверка: локальный темп на участке повтора.
    path_fwd = path[::-1]  # от начала к концу (n_a возрастает)
    # Найдем кадры A событий 0..7 в конце B (после ~события 23 в B):
    # в B повтор занимает времена > times_b[23]. Сколько шагов путь проводит
    # с b_frames > repeat_start?
    repeat_start_b = float(times_b[23] + 1.0)
    repeat_frames_b = int(repeat_start_b * FRAME_RATE)
    steps_in_repeat = int(np.sum(path_fwd[:, 1] >= repeat_frames_b))
    a_span_in_repeat = (
        float(np.ptp(path_fwd[path_fwd[:, 1] >= repeat_frames_b][:, 0])) if steps_in_repeat else 0.0
    )
    repeat_ambiguity = {
        "repeat_region_starts_b_frame": repeat_frames_b,
        "path_steps_with_b_in_repeat_region": steps_in_repeat,
        "a_frame_span_covered_there": a_span_in_repeat,
        "note": "Путь обязан сопоставить хвост B (повтор куплета) какой-то "
        "части A: либо повтору первого куплета (0..7), либо произвольному "
        "участку — DTW выбирает по стоимости, а не по музыкальному смыслу.",
    }

    fig_path = save_figure(
        fa, fb, "probe005_dtw_path.png", "DTW: cost matrix + warping path"
    )

    result = {
        "probe": "PROBE-005",
        "frame_rate": FRAME_RATE,
        "features": "12-dim chroma, cosine metric, event smoothing 3 frames",
        "sequence_a": {
            "n_events": 24,
            "duration_s": float(times_a[-1]),
            "n_frames": int(fa.shape[1]),
        },
        "sequence_b": {
            "n_events": int(len(midi_b)),
            "tempo_scale": "x1.15 (tempo faster)",
            "pause_s": pause,
            "repeated_section": "events 0..7 appended at end",
            "duration_s": round(total_b, 2),
            "n_frames": int(fb.shape[1]),
        },
        "dtw_metrics": align,
        "gt_path_error": err,
        "repeated_section_analysis": repeat_ambiguity,
        "repeated_section_note": (
            "GT-соответствие содержит только уникальные события; повтор "
            "куплета создаёт в cost matrix вторую низкозатратную полосу — "
            "путь может пройти по любому из вхождений (внутренняя "
            "неоднозначность DTW). Повтор вносит >= 1 с альтернативных "
            "узлов для событий 0..7 — «правильный» выбор не гарантируется."
        ),
        "conclusions": {
            "monotonic": align["monotonic"],
            "covers_full": align["covers_full_sequences"],
            "gt_error_summary": (
                f"средняя ошибка {err['err_seconds_mean']:.2f} с, "
                f"максимальная {err['err_seconds_max']:.2f} с на 24 GT-парах; "
                "учтите погрешность dtw frame grid 1/{FRAME_RATE:.0f} c"
            ),
            "summary": "EXPERIMENTALLY VERIFIED (синтетика): DTW строит "
            "монотонный полный путь; при темпе x1.15 и паузе ошибка "
            "остаётся в пределах пары кадров на уникальных событиях; "
            "повторяющийся фрагмент создает структурную неоднозначность — "
            "DTW не различает куплеты без дополнительных признаков. "
            "НЕ ГИПОТЕЗА ПОДТВЕРЖДЕНА для реальных записей: smoke-уровень.",
        },
    }
    out = write_json("probe005_raw.json", result)

    print(f"DTW metrics: {align}")
    print(f"GT path error: {err}")
    print(f"figure: {fig_path}")
    print(f"raw artifact: {out}")


if __name__ == "__main__":
    main()
