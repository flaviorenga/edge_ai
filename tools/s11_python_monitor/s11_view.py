# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import sys
from collections import deque
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.transforms import blended_transform_factory

from s11_plot import (BAND_GRAYS, BANDS, CODE_MV, FS_HZ, LINE_BLUE, MM,
                      RECORD_DTYPE, RMS_SCALE, block_bands, block_spectrum,
                      nature_style, session_last)

BASE_BLOCKS = 16
AVERAGE_BLOCKS = 8
HISTORY_SEC = 60.0
CELL_SEC = 0.25
GRAM_BINS = 8
ALARM_DB = 10.0
LEVEL_MIN_DB = -6.0
LEVEL_MAX_DB = 40.0
GRAM_SPAN_DB = 40.0
REPORT_EVERY = 8
WAIT_MAX_SEC = 2.0

REF_GRAY = "#9a9a9a"
ALARM_RED = "#D55E00"
BAND_KEYS = ("low", "mid", "ultra")


def bin_mv(
    power: np.ndarray
) -> np.ndarray:

    # NOTE: power of each FFT bin -> RMS in mV, DC bin out
    return np.maximum(np.sqrt(RMS_SCALE * power[1:]) * CODE_MV, 1e-5)


def gram_db(
    power: np.ndarray
) -> np.ndarray:

    # NOTE: GRAM_BINS bins -> one row (781 Hz), mean power in dB re 1 mV
    rows_mv = bin_mv(power).reshape(-1, GRAM_BINS)
    return 10.0 * np.log10(np.mean(rows_mv ** 2, axis=1))


def view_create() -> tuple:

    nature_style()
    figure, axes = plt.subplot_mosaic(
        [["bars", "spec"], ["gram", "gram"]],
        figsize=(183 * MM, 125 * MM), width_ratios=[1.0, 2.4],
        height_ratios=[1.0, 1.1], layout="constrained"
    )
    axis_bars, axis_spec, axis_gram = axes["bars"], axes["spec"], axes["gram"]

    # NOTE: panel a -> level of each band above the reference
    bars = axis_bars.bar(range(3), [0.0, 0.0, 0.0], width=0.6,
                         color=LINE_BLUE, zorder=2)
    values = [axis_bars.text(i, 0.0, "", ha="center", va="bottom",
                             fontsize=6) for i in range(3)]
    axis_bars.axhline(0.0, color="#222222", linewidth=0.5)
    axis_bars.axhline(ALARM_DB, color=ALARM_RED, linewidth=0.6,
                      linestyle="--")
    axis_bars.text(2.45, ALARM_DB, "Alarm", color=ALARM_RED, fontsize=6,
                   ha="right", va="bottom")
    axis_bars.set_xticks(range(3), [name for name, _, _ in BANDS])
    axis_bars.set_xlim(-0.6, 2.6)
    axis_bars.set_ylim(LEVEL_MIN_DB, LEVEL_MAX_DB)
    axis_bars.set_ylabel("Level Above Reference (dB)")
    status = axis_bars.set_title(f"Reference 0/{BASE_BLOCKS}", loc="left")

    # NOTE: panel b -> spectrum of the last blocks over the reference
    freq_khz = np.arange(1, 1025) * FS_HZ / 2048 / 1000.0
    upper = blended_transform_factory(axis_spec.transData,
                                      axis_spec.transAxes)
    for (name, low, high), gray in zip(BANDS, BAND_GRAYS):
        axis_spec.axvspan(low / 1000.0, high / 1000.0, color=gray,
                          linewidth=0, zorder=0)
        axis_spec.text(max((low + high) / 2000.0, 0.6), 0.97, name,
                       transform=upper, ha="center" if low else "left",
                       va="top", fontsize=6)
    (ref_line,) = axis_spec.plot(freq_khz, np.full(freq_khz.size, np.nan),
                                 color=REF_GRAY, linewidth=0.8,
                                 label="Reference")
    (avg_line,) = axis_spec.plot(freq_khz, np.full(freq_khz.size, np.nan),
                                 color=LINE_BLUE, linewidth=0.6,
                                 label=f"Last {AVERAGE_BLOCKS} Blocks")
    axis_spec.set_xlim(0.0, FS_HZ / 2000.0)
    axis_spec.set_yscale("log")
    axis_spec.set_ylim(1e-3, 1.0)
    axis_spec.set_xlabel("Frequency (kHz)")
    axis_spec.set_ylabel("Bin RMS (mV)")
    axis_spec.set_title("Spectrum", loc="left")
    axis_spec.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2,
                     frameon=False, fontsize=6, borderaxespad=0.2)

    # NOTE: panel c -> one column per CELL_SEC, last HISTORY_SEC seconds
    cells = int(HISTORY_SEC / CELL_SEC)
    grid = np.full((freq_khz.size // GRAM_BINS, cells), np.nan)
    image = axis_gram.imshow(grid, origin="lower", aspect="auto",
                             cmap="viridis", interpolation="nearest",
                             extent=[-HISTORY_SEC, 0.0, 0.0,
                                     FS_HZ / 2000.0])
    for _, _, high in BANDS:
        axis_gram.axhline(high / 1000.0, color="white", linewidth=0.5,
                          linestyle=":", alpha=0.8)
    axis_gram.set_xlabel("Time (s)")
    axis_gram.set_ylabel("Frequency (kHz)")
    axis_gram.set_title("Spectrogram", loc="left")
    colorbar = figure.colorbar(image, ax=axis_gram, pad=0.01, fraction=0.03)
    colorbar.set_label("Level (dB re 1 mV)")
    colorbar.outline.set_linewidth(0.6)

    for axis, letter in ((axis_bars, "a"), (axis_spec, "b"),
                         (axis_gram, "c")):
        axis.text(-0.02, 1.02, letter, transform=axis.transAxes,
                  fontsize=8, fontweight="bold", ha="right", va="bottom")

    # NOTE: layout computed once -> each refresh only redraws the data
    figure.canvas.draw()
    figure.set_layout_engine("none")

    view = {
        "bars": bars, "values": values, "status": status,
        "ref_line": ref_line, "avg_line": avg_line, "image": image,
        "grid": grid, "grid_t": None, "base": [], "ref": None,
        "last": deque(maxlen=AVERAGE_BLOCKS), "figure": figure,
    }
    return figure, view


def reference_build(
    view: dict
) -> dict:

    # NOTE: median over the base blocks -> one loud block does not count
    powers = np.array([power for power, _ in view["base"]])
    ref = {"power": np.median(powers, axis=0)}
    for key in BAND_KEYS:
        ref[key] = float(np.median([bands[key] for _, bands in view["base"]]))

    floor_db = float(np.percentile(gram_db(ref["power"]), 5)) - 3.0
    view["image"].set_clim(floor_db, floor_db + GRAM_SPAN_DB)
    view["ref_line"].set_ydata(bin_mv(ref["power"]))
    return ref


def view_update(
    view: dict,
    codes: np.ndarray,
    t: float
) -> dict:

    power = block_spectrum(codes)
    bands = block_bands(codes)
    level_db = gram_db(power)

    # NOTE: panel c -> shift the grid by the cells passed, then fill them
    if view["grid_t"] is None:
        view["grid_t"] = t
        floor_db = float(np.percentile(level_db, 5)) - 3.0
        view["image"].set_clim(floor_db, floor_db + GRAM_SPAN_DB)
    shift = int((t - view["grid_t"]) / CELL_SEC)
    if shift > 0:
        view["grid"] = np.roll(view["grid"], -shift, axis=1)
        view["grid_t"] += shift * CELL_SEC
    view["grid"][:, -max(shift, 1):] = level_db[:, None]
    view["image"].set_data(view["grid"])

    # NOTE: panel b -> mean power of the last AVERAGE_BLOCKS blocks
    view["last"].append(power)
    view["avg_line"].set_ydata(bin_mv(np.mean(view["last"], axis=0)))

    # NOTE: panel a -> wait for BASE_BLOCKS blocks, then dB above reference
    result = {"ready": view["ref"] is not None, "alarm": []}
    if view["ref"] is None:
        view["base"].append((power, bands))
        view["status"].set_text(f"Reference {len(view['base'])}/"
                                f"{BASE_BLOCKS}")
        if len(view["base"]) == BASE_BLOCKS:
            view["ref"] = reference_build(view)
            result["ref"] = view["ref"]
        return result

    for i, key in enumerate(BAND_KEYS):
        above_db = 20.0 * np.log10(max(bands[key], 1e-6) / view["ref"][key])
        result[key] = above_db
        shown = min(max(above_db, LEVEL_MIN_DB), LEVEL_MAX_DB)
        view["bars"][i].set_height(shown)
        view["bars"][i].set_color(ALARM_RED if above_db >= ALARM_DB
                                  else LINE_BLUE)
        view["values"][i].set_position((i, max(shown, 0.0) + 0.5))
        view["values"][i].set_text(f"{round(above_db):+d}")
        if above_db >= ALARM_DB:
            result["alarm"].append(BANDS[i][0])

    if result["alarm"]:
        view["status"].set_text("Alarm · " + ", ".join(result["alarm"]))
        view["status"].set_color(ALARM_RED)
    else:
        view["status"].set_text("Normal")
        view["status"].set_color("#222222")
    return result


def main() -> None:

    # NOTE: python s11_view.py [session dir] [speed, 1 = real time, 0 = fast]
    session = (Path(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1]
               else session_last())
    speed = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
    fast = speed <= 0.0

    records = np.fromfile(session / "blocks.bin", dtype=RECORD_DTYPE)
    span = records["t"][-1] - records["t"][0]
    print(f"data | {session.name} | blocks {len(records)}"
          f" | span {span:.0f} s | speed {'fast' if fast else f'{speed:g}x'}",
          flush=True)

    figure, view = view_create()
    if not fast:
        plt.show(block=False)

    last_t = float(records["t"][0])
    alarm_last = []
    alarm_count = {name: 0 for name, _, _ in BANDS}
    count = 0
    ready = 0
    try:
        for record in records:
            if not fast and not plt.fignum_exists(figure.number):
                break
            t = float(record["t"])
            wait = 0.0 if fast else min(max(t - last_t, 0.0),
                                        WAIT_MAX_SEC) / speed
            last_t = t
            result = view_update(view, record["x"], t)
            count += 1

            if "ref" in result:
                ref = result["ref"]
                print(f"ref  | {BASE_BLOCKS} blocks | low {ref['low']:.2f}"
                      f" | mid {ref['mid']:.2f} | ultra {ref['ultra']:.2f}"
                      f" code", flush=True)
            if result["ready"]:
                ready += 1
                for name in result["alarm"]:
                    alarm_count[name] += 1

            # NOTE: fast -> print only the changes, replay -> also every 8
            if result["ready"] and (result["alarm"] != alarm_last
                                    or (not fast
                                        and count % REPORT_EVERY == 0)):
                state = ("alarm " + ",".join(result["alarm"]).lower()
                         if result["alarm"] else "normal")
                print(f"view | block {record['id']}"
                      f" | low {result['low']:+5.1f} dB"
                      f" | mid {result['mid']:+5.1f} dB"
                      f" | ultra {result['ultra']:+5.1f} dB | {state}",
                      flush=True)
                alarm_last = result["alarm"]
            if not fast:
                plt.pause(max(wait, 0.01))
    except KeyboardInterrupt:
        pass

    share = " | ".join(f"{name.lower()} {alarm_count[name]}"
                       f" ({100.0 * alarm_count[name] / max(ready, 1):.1f} %)"
                       for name, _, _ in BANDS)
    print(f"sum  | {ready} blocks | alarm {share}", flush=True)
    for suffix in ("pdf", "png"):
        target = session / f"view_{record['id']}.{suffix}"
        figure.savefig(target)
        print(f"file | {target.name}", flush=True)
    print(f"exit | {count} blocks", flush=True)
    if fast or plt.fignum_exists(figure.number):
        plt.show()


if __name__ == "__main__":
    main()
