# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import soundfile
from scipy import signal

from front_end import FS_OUT_HZ, HOP, PATCH_FRAMES, log_mel, mel_matrix

SAMPLE_SCALE = 4.0          # 4 LSB = 1 ADC code
LEVEL_SEC = 1.0             # [s] window of one level value
SNR_MIN_DB = 10.0           # [dB] acceptance of the bench (S1.2)
PSD_SIZE = 32768            # Welch segment -> 0.76 Hz per bin
PEAK_LOW_HZ = 60.0          # [Hz] search band of the blade pass line
PEAK_HIGH_HZ = 300.0        # [Hz]
FRAMES = (512, 1024)        # FFT sizes of the 512 vs 1024 check

SPEEDS = ("off", "low", "med", "high")
SPEED_COLORS = {"off": "#9a9a9a", "low": "#9ecae1", "med": "#4292c6",
                "high": "#08519c"}
INK = "#222222"
MM = 1.0 / 25.4

SCRIPT_DIR = Path(__file__).resolve().parent
PILOT_DIR = SCRIPT_DIR / "data" / "s12" / "pilot"


def nature_style() -> None:

    # NOTE: nature figure guide -> sans serif 5-7 pt, thin lines, no box
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "font.size": 7, "axes.labelsize": 7, "axes.titlesize": 7,
        "xtick.labelsize": 6, "ytick.labelsize": 6,
        "axes.linewidth": 0.6, "lines.linewidth": 0.8,
        "xtick.major.width": 0.6, "ytick.major.width": 0.6,
        "xtick.minor.width": 0.4, "ytick.minor.width": 0.4,
        "xtick.direction": "out", "ytick.direction": "out",
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.edgecolor": INK, "axes.labelcolor": INK,
        "xtick.color": INK, "ytick.color": INK, "text.color": INK,
        "pdf.fonttype": 42, "savefig.dpi": 300,
    })


def session_load(
    folder: Path,
    speed: str
) -> np.ndarray:

    # NOTE: last session with label fan_<speed> -> WAV in ADC codes
    sessions = sorted(folder.glob(f"s12_*_fan_{speed}"))
    if not sessions:
        sys.exit(f"data | no fan_{speed} session in {folder}")
    samples, fs_hz = soundfile.read(sessions[-1] / "audio.wav",
                                    dtype="int16")
    assert fs_hz == FS_OUT_HZ
    return samples / SAMPLE_SCALE


def level_rms(
    codes: np.ndarray
) -> np.ndarray:

    # NOTE: one rms per second, mean out -> the mic bias does not count
    size = int(LEVEL_SEC * FS_OUT_HZ)
    parts = codes[:len(codes) // size * size].reshape(-1, size)
    return parts.std(axis=1)


def patch_features(
    codes: np.ndarray,
    frame: int
) -> np.ndarray:

    # NOTE: patches of PATCH_FRAMES frames side by side -> one image each,
    #       then the mean of each band over time and the mean level out
    #       -> the feature keeps the shape of the spectrum, not the loudness
    weights = mel_matrix(frame)
    size = frame + (PATCH_FRAMES - 1) * HOP
    images = [log_mel(codes[i:i + size], weights, frame)
              for i in range(0, len(codes) - size + 1, size)]
    features = np.array([image.mean(axis=1) for image in images])
    return features - features.mean(axis=1, keepdims=True)


def centroid_accuracy(
    features: dict
) -> float:

    # NOTE: first half of each session -> class centroid, second half
    #       -> test with the nearest centroid (no time overlap)
    centroids = {}
    tests = []
    for speed, rows in features.items():
        half = len(rows) // 2
        centroids[speed] = rows[:half].mean(axis=0)
        tests += [(speed, row) for row in rows[half:]]
    names = list(centroids)
    table = np.array([centroids[name] for name in names])
    hits = sum(names[int(np.argmin(np.linalg.norm(table - row, axis=1)))]
               == speed for speed, row in tests)
    return 100.0 * hits / len(tests)


def figure_draw(
    folder: Path,
    spectra: dict,
    snr_db: dict,
    images: dict
) -> None:

    nature_style()
    figure = plt.figure(figsize=(183 * MM, 150 * MM), layout="constrained")
    grid = figure.add_gridspec(3, 3, height_ratios=[1.1, 1.0, 1.0])
    axis_psd = figure.add_subplot(grid[0, :2])
    axis_snr = figure.add_subplot(grid[0, 2])

    # NOTE: panel a -> PSD on log axes, blade pass lines at low frequency
    for speed in SPEEDS:
        freq_hz, power = spectra[speed]
        axis_psd.loglog(freq_hz[1:], power[1:], color=SPEED_COLORS[speed],
                        linewidth=0.6, label=speed.capitalize())
    axis_psd.set_xlim(20.0, FS_OUT_HZ / 2.0)
    axis_psd.set_xlabel("Frequency (Hz)")
    axis_psd.set_ylabel("Power Density (code$^2$/Hz)")
    axis_psd.set_title("Spectrum", loc="left")
    axis_psd.legend(frameon=False, fontsize=6, ncol=4, loc="upper right")

    # NOTE: panel b -> SNR of each speed over the fan off session
    names = [speed for speed in SPEEDS if speed != "off"]
    axis_snr.bar(range(3), [snr_db[name] for name in names], width=0.6,
                 color=[SPEED_COLORS[name] for name in names], zorder=2)
    axis_snr.axhline(SNR_MIN_DB, color="#D55E00", linewidth=0.6,
                     linestyle="--")
    axis_snr.text(2.45, SNR_MIN_DB, "Limit", color="#D55E00", fontsize=6,
                  ha="right", va="bottom")
    axis_snr.set_xticks(range(3), [name.capitalize() for name in names])
    axis_snr.set_ylabel("SNR Over Fan Off (dB)")
    axis_snr.set_title("Signal to Noise", loc="left")

    # NOTE: panels c-h -> one log-Mel patch per speed and FFT size
    low = min(image.min() for image in images.values())
    high = max(image.max() for image in images.values())
    for row, frame in enumerate(FRAMES, start=1):
        for col, name in enumerate(names):
            axis = figure.add_subplot(grid[row, col])
            shown = axis.imshow(images[(frame, name)], origin="lower",
                                aspect="auto", cmap="viridis",
                                vmin=low, vmax=high)
            axis.set_title(f"{name.capitalize()} · FFT {frame}", loc="left")
            axis.set_xlabel("Frame")
            if col == 0:
                axis.set_ylabel("Mel Band")
    colorbar = figure.colorbar(shown, ax=figure.axes[-3:], pad=0.01,
                               fraction=0.03)
    colorbar.set_label("Log Power")
    colorbar.outline.set_linewidth(0.6)

    for axis, letter in zip(figure.axes[:8], "abcdefgh"):
        axis.text(-0.02, 1.02, letter, transform=axis.transAxes,
                  fontsize=8, fontweight="bold", ha="right", va="bottom")
    for suffix in ("pdf", "png"):
        target = folder / f"bench_fan.{suffix}"
        figure.savefig(target)
        print(f"file  | {target.name}", flush=True)


def main() -> None:

    # NOTE: python bench_check.py [folder with the fan_* sessions]
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else PILOT_DIR
    codes = {speed: session_load(folder, speed) for speed in SPEEDS}
    print(f"data  | {folder.name} | sessions {len(codes)}"
          f" | {len(codes['off']) / FS_OUT_HZ:.0f} s each", flush=True)

    # NOTE: level -> median of the rms per second, robust to a car passby
    floor = float(np.median(level_rms(codes["off"])))
    snr_db = {}
    for speed in SPEEDS:
        rms = level_rms(codes[speed])
        median = float(np.median(rms))
        line = (f"level | {speed:4s} | rms {median:6.2f} code"
                f" | p90 {np.percentile(rms, 90):6.2f}")
        if speed != "off":
            signal_power = max(median ** 2 - floor ** 2, 1e-12)
            snr_db[speed] = 10.0 * np.log10(signal_power / floor ** 2)
            verdict = "ok" if snr_db[speed] >= SNR_MIN_DB else "low"
            line += f" | snr {snr_db[speed]:+5.1f} dB | {verdict}"
        print(line, flush=True)

    # NOTE: blade pass line -> strongest peak over the fan off spectrum
    spectra = {speed: signal.welch(codes[speed], fs=FS_OUT_HZ,
                                   nperseg=PSD_SIZE)
               for speed in SPEEDS}
    freq_hz, power_off = spectra["off"]
    band = (freq_hz >= PEAK_LOW_HZ) & (freq_hz <= PEAK_HIGH_HZ)
    for speed in SPEEDS[1:]:
        ratio = spectra[speed][1][band] / power_off[band]
        peak = int(np.argmax(ratio))
        print(f"peak  | {speed:4s} | {freq_hz[band][peak]:6.1f} Hz"
              f" | {10.0 * np.log10(ratio[peak]):+5.1f} dB over off",
              flush=True)

    # NOTE: 512 vs 1024 -> nearest centroid on the shape of the spectrum
    images = {}
    for frame in FRAMES:
        features = {speed: patch_features(codes[speed], frame)
                    for speed in SPEEDS}
        accuracy = centroid_accuracy(features)
        print(f"class | FFT {frame:4d} | {len(features['off'])} patches"
              f" each | accuracy {accuracy:5.1f} %", flush=True)
        for speed in SPEEDS[1:]:
            size = frame + (PATCH_FRAMES - 1) * HOP
            start = len(codes[speed]) // 2
            images[(frame, speed)] = log_mel(
                codes[speed][start:start + size], mel_matrix(frame), frame)

    figure_draw(folder, spectra, snr_db, images)
    plt.show()


if __name__ == "__main__":
    main()
