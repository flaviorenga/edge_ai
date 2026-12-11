# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import soundfile

from bench_check import FRAMES, INK, MM, SAMPLE_SCALE, nature_style
from front_end import (FS_OUT_HZ, HOP, MEL_BANDS, PATCH_FRAMES, log_mel,
                       mel_matrix)
from paths import BENCH_PILOT_DIR

SPEEDS = ("low", "med", "high")
FRAME_COLORS = {512: "#0072B2", 1024: "#E69F00"}
CONTROL_COLOR = "#9a9a9a"
AUC_GAIN = 0.05             # 1024 wins only with this much more tape AUC


def session_pick(
    folder: Path,
    label: str,
    index: int
) -> np.ndarray:

    # NOTE: sessions with label <label> in time order -> 0 first, -1 last
    sessions = sorted(folder.glob(f"s12_*_{label}"))
    if not sessions:
        sys.exit(f"data | no {label} session in {folder}")
    samples, fs_hz = soundfile.read(sessions[index] / "audio.wav",
                                    dtype="int16")
    assert fs_hz == FS_OUT_HZ
    return samples / SAMPLE_SCALE


def patch_profiles(
    codes: np.ndarray,
    frame: int
) -> np.ndarray:

    # NOTE: one row per patch -> mean of each band minus the patch level
    #       (shape of the spectrum) + std of each band over time
    #       (a tick at each turn of the blade shows up here)
    weights = mel_matrix(frame)
    size = frame + (PATCH_FRAMES - 1) * HOP
    rows = []
    for i in range(0, len(codes) - size + 1, size):
        image = log_mel(codes[i:i + size], weights, frame)
        mean = image.mean(axis=1)
        rows.append(np.concatenate([mean - mean.mean(), image.std(axis=1)]))
    return np.array(rows)


def nearest_score(
    train: np.ndarray,
    rows: np.ndarray
) -> np.ndarray:

    # NOTE: anomaly score -> distance to the nearest normal train patch
    gaps = rows[:, None, :] - train[None, :, :]
    return np.sqrt((gaps ** 2).sum(axis=2)).min(axis=1)


def auc(
    normal: np.ndarray,
    other: np.ndarray
) -> float:

    # NOTE: chance that a random other patch scores above a random normal
    #       one -> 0.5 = no difference, 1.0 = full split
    above = (other[:, None] > normal[None, :]).mean()
    tie = (other[:, None] == normal[None, :]).mean()
    return float(above + 0.5 * tie)


def figure_draw(
    folder: Path,
    deltas: dict,
    results: dict
) -> None:

    nature_style()
    figure = plt.figure(figsize=(183 * MM, 60 * MM), layout="constrained")
    grid = figure.add_gridspec(1, 2, width_ratios=[1.6, 1.0])
    axis_delta = figure.add_subplot(grid[0, 0])
    axis_auc = figure.add_subplot(grid[0, 1])

    # NOTE: panel a -> tape minus normal, mean log-Mel of each band
    styles = {"low": ":", "med": "--", "high": "-"}
    for frame in FRAMES:
        for speed in SPEEDS:
            axis_delta.plot(deltas[(frame, speed)], color=FRAME_COLORS[frame],
                            linestyle=styles[speed],
                            label=f"FFT {frame} · {speed.capitalize()}")
    axis_delta.axhline(0.0, color=INK, linewidth=0.4)
    axis_delta.set_xlabel("Mel Band")
    axis_delta.set_ylabel("Tape Minus Normal (Log Power)")
    axis_delta.set_title("Spectrum Change", loc="left")
    axis_delta.legend(frameon=False, fontsize=5, ncol=2)

    # NOTE: panel b -> tape AUC per FFT size, control = normal vs normal
    x = np.arange(len(SPEEDS))
    for shift, frame in zip((-0.2, 0.2), FRAMES):
        axis_auc.bar(x + shift, [results[(frame, s)][0] for s in SPEEDS],
                     width=0.36, color=FRAME_COLORS[frame], zorder=2,
                     label=f"Tape · FFT {frame}")
        axis_auc.scatter(x + shift, [results[(frame, s)][2] for s in SPEEDS],
                         s=8, color=CONTROL_COLOR, edgecolor=INK,
                         linewidth=0.4, zorder=3,
                         label="Control" if frame == FRAMES[0] else None)
    axis_auc.axhline(0.5, color=INK, linewidth=0.4, linestyle="--")
    axis_auc.set_ylim(0.0, 1.25)
    axis_auc.set_yticks(np.linspace(0.0, 1.0, 6))
    axis_auc.set_xticks(x, [speed.capitalize() for speed in SPEEDS])
    axis_auc.set_ylabel("AUC")
    axis_auc.set_title("Tape vs Normal", loc="left")
    axis_auc.legend(frameon=False, fontsize=5, ncol=3, loc="upper center",
                    handlelength=1.0, columnspacing=0.8)

    for axis, letter in zip(figure.axes, "ab"):
        axis.text(-0.02, 1.02, letter, transform=axis.transAxes,
                  fontsize=8, fontweight="bold", ha="right", va="bottom")
    for suffix in ("pdf", "png"):
        target = folder / f"bench_tape.{suffix}"
        figure.savefig(target)
        print(f"file  | {target.name}", flush=True)


def main() -> None:

    # NOTE: python bench_tape.py [folder with the fan_* sessions]
    #       normal = last fan_<speed> (after the tape), control = first one
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else BENCH_PILOT_DIR
    deltas = {}
    results = {}
    for speed in SPEEDS:
        normal = session_pick(folder, f"fan_{speed}", -1)
        control = session_pick(folder, f"fan_{speed}", 0)
        tape = session_pick(folder, f"fan_{speed}_tape", -1)
        print(f"data  | {speed:4s} | rms normal {normal.std():5.2f}"
              f" | control {control.std():5.2f} | tape {tape.std():5.2f}"
              f" code", flush=True)

        for frame in FRAMES:
            rows = patch_profiles(normal, frame)
            half = len(rows) // 2
            train, test = rows[:half], rows[half:]
            score_test = nearest_score(train, test)
            rows_tape = patch_profiles(tape, frame)
            score_tape = nearest_score(train, rows_tape)
            score_ctrl = nearest_score(train, patch_profiles(control, frame))
            detect = 100.0 * np.mean(score_tape > score_test.max())
            results[(frame, speed)] = (auc(score_test, score_tape), detect,
                                       auc(score_test, score_ctrl))
            delta = (rows_tape[:, :MEL_BANDS].mean(axis=0)
                     - rows[:, :MEL_BANDS].mean(axis=0))
            deltas[(frame, speed)] = delta
            print(f"tape  | {speed:4s} | FFT {frame:4d}"
                  f" | auc {results[(frame, speed)][0]:4.2f}"
                  f" | detect {detect:5.1f} %"
                  f" | control auc {results[(frame, speed)][2]:4.2f}"
                  f" | delta {np.abs(delta).max():4.2f}"
                  f" at band {int(np.argmax(np.abs(delta)))}", flush=True)

    # NOTE: rule fixed before the data -> 1024 only for a clear gain
    gain = np.mean([results[(1024, s)][0] - results[(512, s)][0]
                    for s in SPEEDS])
    pick = 1024 if gain >= AUC_GAIN else 512
    print(f"pick  | FFT {pick} | mean auc gain of 1024 {gain:+.3f}"
          f" | limit {AUC_GAIN:+.3f}", flush=True)

    figure_draw(folder, deltas, results)
    plt.show()


if __name__ == "__main__":
    main()
