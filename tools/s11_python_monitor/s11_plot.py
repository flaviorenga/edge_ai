# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.transforms import blended_transform_factory

FS_HZ = 200000
BLOCK_SIZE = 2048
ADC_BITS = 14
VREF_VOLT = 2.75
CODE_MV = VREF_VOLT * 1000.0 / 2 ** ADC_BITS

# NOTE: band edges as in the firmware (LOW/MID/ULTRA_EDGE_HZ)
BANDS = (("Low", 0.0, 4000.0), ("Mid", 4000.0, 20000.0),
         ("Ultra", 20000.0, 80000.0))
BAND_GRAYS = ("#f2f2f2", "#e4e4e4", "#d6d6d6")
LAST_BINS = [int((edge * BLOCK_SIZE - 1) // FS_HZ) for _, _, edge in BANDS]

HANN = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(BLOCK_SIZE) / BLOCK_SIZE)
HANN_MEAN_SQUARE = 0.375
RMS_SCALE = 2.0 / (BLOCK_SIZE * BLOCK_SIZE * HANN_MEAN_SQUARE)

LINE_BLUE = "#0072B2"
INK = "#222222"
MM = 1.0 / 25.4

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR / "data"
RECORD_DTYPE = np.dtype([("id", "<u4"), ("t", "<f8"),
                         ("x", "<u2", BLOCK_SIZE)])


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


def block_spectrum(
    codes: np.ndarray
) -> np.ndarray:

    # NOTE: same chain as the firmware -> mean out, Hann, real FFT
    center = codes.astype(np.float64) - codes.mean()
    fourier = np.fft.rfft(center * HANN)
    return np.abs(fourier) ** 2


def block_bands(
    codes: np.ndarray
) -> dict:

    # NOTE: RMS in ADC codes, same numbers as "time low mid ultra" on UART
    center = codes.astype(np.float64) - codes.mean()
    power = block_spectrum(codes)
    first = 1
    bands = {"time": float(np.sqrt(np.mean(center ** 2)))}
    for (name, _, _), last in zip(BANDS, LAST_BINS):
        bands[name.lower()] = float(np.sqrt(RMS_SCALE
                                            * power[first:last + 1].sum()))
        first = last + 1
    return bands


def panel_create() -> tuple:

    nature_style()
    figure, (axis_wave, axis_spec) = plt.subplots(
        1, 2, figsize=(183 * MM, 62 * MM),
        gridspec_kw={"width_ratios": [1.0, 1.25]}, layout="constrained"
    )

    time_ms = np.arange(BLOCK_SIZE) / FS_HZ * 1000.0
    zeros = np.zeros(BLOCK_SIZE)
    (wave_line,) = axis_wave.plot(time_ms, zeros, color=LINE_BLUE,
                                  linewidth=0.5)
    axis_wave.set_xlim(0.0, time_ms[-1])
    axis_wave.set_xlabel("Time (ms)")
    axis_wave.set_ylabel("Amplitude (mV)")
    axis_wave.set_title("Waveform", loc="left")

    freq_khz = np.arange(1, BLOCK_SIZE // 2 + 1) * FS_HZ / BLOCK_SIZE / 1000.0
    upper = blended_transform_factory(axis_spec.transData,
                                      axis_spec.transAxes)
    for (name, low, high), gray in zip(BANDS, BAND_GRAYS):
        axis_spec.axvspan(low / 1000.0, high / 1000.0, color=gray,
                          linewidth=0, zorder=0)
        axis_spec.text(max((low + high) / 2000.0, 0.6), 0.97, name,
                       transform=upper, ha="center" if low else "left",
                       va="top", fontsize=6)
    (spec_line,) = axis_spec.plot(freq_khz, np.ones(freq_khz.size),
                                  color=LINE_BLUE, linewidth=0.6)
    axis_spec.set_xlim(0.0, FS_HZ / 2000.0)
    axis_spec.set_yscale("log")
    axis_spec.set_xlabel("Frequency (kHz)")
    axis_spec.set_ylabel("Bin RMS (mV)")
    axis_spec.set_title("Spectrum", loc="left")

    for axis, letter in ((axis_wave, "a"), (axis_spec, "b")):
        axis.text(-0.16, 1.06, letter, transform=axis.transAxes,
                  fontsize=8, fontweight="bold", va="bottom")

    note = axis_wave.text(1.0, 1.02, "", transform=axis_wave.transAxes,
                          ha="right", va="bottom", fontsize=6)
    lines = {"wave": wave_line, "spec": spec_line, "note": note,
             "axis_wave": axis_wave, "axis_spec": axis_spec}
    return figure, lines


def panel_update(
    figure: plt.Figure,
    lines: dict,
    codes: np.ndarray,
    block_id: int
) -> None:

    # NOTE: waveform -> mean out, codes to mV
    wave_mv = (codes.astype(np.float64) - codes.mean()) * CODE_MV
    lines["wave"].set_ydata(wave_mv)
    peak = max(np.abs(wave_mv).max(), CODE_MV) * 1.1
    lines["axis_wave"].set_ylim(-peak, peak)

    # NOTE: spectrum -> RMS of each bin in mV, DC bin out
    spec_mv = np.sqrt(RMS_SCALE * block_spectrum(codes)[1:]) * CODE_MV
    spec_mv = np.maximum(spec_mv, 1e-4)
    lines["spec"].set_ydata(spec_mv)
    lines["axis_spec"].set_ylim(np.percentile(spec_mv, 1) / 2.0,
                                spec_mv.max() * 4.0)

    lines["note"].set_text(f"Block {block_id}")
    figure.canvas.draw_idle()


def session_last() -> Path:

    sessions = sorted(DATA_DIR.glob("s11_*"))
    if not sessions:
        sys.exit(f"data | no session in {DATA_DIR}")
    return sessions[-1]


def main() -> None:

    # NOTE: python s11_plot.py [session dir] [block index, -1 = last]
    session = Path(sys.argv[1]) if len(sys.argv) > 1 else session_last()
    index = int(sys.argv[2]) if len(sys.argv) > 2 else -1

    meta = json.loads((session / "meta.json").read_text())
    records = np.fromfile(session / "blocks.bin", dtype=RECORD_DTYPE)
    print(f"data | {session.name} | blocks {len(records)}"
          f" | fs {meta['fs_hz']} Hz", flush=True)

    record = records[index]
    codes = record["x"]
    bands = block_bands(codes)
    print(f"plot | block {record['id']} | mean {codes.mean():.0f} code"
          f" | time {bands['time']:.2f} | low {bands['low']:.2f}"
          f" | mid {bands['mid']:.2f} | ultra {bands['ultra']:.2f}",
          flush=True)

    figure, lines = panel_create()
    panel_update(figure, lines, codes, int(record["id"]))
    for suffix in ("pdf", "png"):
        target = session / f"panel_{record['id']}.{suffix}"
        figure.savefig(target)
        print(f"file | {target.name}", flush=True)
    plt.show()


if __name__ == "__main__":
    main()