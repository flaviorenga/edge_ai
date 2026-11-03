import sys
import csv
import math
from pathlib import Path
from datetime import datetime
import numpy as np
import matplotlib as mpl
import matplotlib.pyplot as plt

CLOCK_HZ = 128000000
FS_HZ = 200000
BIN_WIDTH_HZ = FS_HZ / 2048
FLOOR_START_SEC = 2.0
REF_STOP_SEC = 60.0
SETTLE_SHOW_SEC = 0.6

ON_START_SEC = 1.0
ON_STOP_MARGIN_SEC = 0.5
OFF_START_SEC = -8.0
OFF_STOP_SEC = -0.5

ALPHA_MAIN = 0.001
ALPHA_BACKUP = 0.01
PD_DETECT = 0.50
FLAG_P = 0.01
WILSON_Z = 1.96

HARMONICS = (1, 3, 5, 7, 9)
STEP_DBFS = (-42.0, -36.0, -30.0, -24.0, -18.0, -12.0, -6.0, 0.0)
STEP_SEC = 2.0
STEP_MARGIN_SEC = 0.5
STEP_USE_DB = 10.0

WONG = {
    "black": "#000000", "orange": "#E69F00", "sky_blue": "#56B4E9",
    "green": "#009E73", "yellow": "#F0E442", "blue": "#0072B2",
    "vermillion": "#D55E00", "purple": "#CC79A7",
}
BAND_COLORS = {"time": "black", "low": "blue", "mid": "green",
               "ultra": "vermillion"}
BAND_NAMES = {"time": "Totale", "low": "Bassa", "mid": "Media",
              "ultra": "Ultra"}
mpl.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
    "font.size": 6,
    "axes.labelsize": 6,
    "xtick.labelsize": 5,
    "ytick.labelsize": 5,
    "legend.fontsize": 5,
    "axes.linewidth": 0.5,
    "xtick.major.width": 0.5,
    "ytick.major.width": 0.5,
    "xtick.minor.width": 0.4,
    "ytick.minor.width": 0.4,
    "xtick.direction": "out",
    "ytick.direction": "out",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": False,
    "legend.frameon": False,
    "lines.linewidth": 0.8,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "savefig.dpi": 450,
})
FIG_WIDTH_IN = 183 / 25.4


def read_csv(path):
    with open(path) as csv_file:
        return list(csv.DictReader(csv_file))


def after_reset(rows, key):
    start = 0
    for row_index in range(1, len(rows)):
        if float(rows[row_index][key]) < float(rows[row_index - 1][key]):
            start = row_index
    return rows[start:]


def read_column(rows, name):
    return np.array([float(r[name]) for r in rows])


def read_epoch(rows):
    return np.array([datetime.fromisoformat(r["timestamp"]).timestamp()
                     for r in rows])


def load_dwt(session_dir, entry):
    rows = after_reset(read_csv(session_dir / entry["csv_main"]),
                       "hw_time_sec")
    data = {"hw": read_column(rows, "hw_time_sec"),
            "time": read_column(rows, "rms_time"),
            "low": read_column(rows, "rms_low"),
            "mid": read_column(rows, "rms_mid"),
            "ultra": read_column(rows, "rms_ultra"),
            "lost": read_column(rows, "count_lost"),
            "late": read_column(rows, "count_late"),
            "clip": read_column(rows, "frame_clip_count"),
            "cyc": read_column(rows, "cycle_max"),
            "load": read_column(rows, "load_rate")}
    data["block_size"] = int(rows[0]["block_size"])
    data["t"] = read_epoch(rows)
    data["lag"] = (data["t"][-1] - float(entry["t_reset"])) - data["hw"][-1]
    return data


def load_fft(session_dir, entry):
    rows = after_reset(read_csv(session_dir / entry["csv_main"]),
                       "hw_time_sec")
    data = {"hw": read_column(rows, "hw_time_sec"), "t": read_epoch(rows),
            "low": read_column(rows, "low_rms"),
            "mid": read_column(rows, "mid_rms"),
            "ultra": read_column(rows, "ultra_rms"),
            "peak": read_column(rows, "peak_hz"),
            "lost": read_column(rows, "lost"),
            "late": read_column(rows, "late"),
            "clip": read_column(rows, "clip")}
    spectrum_rows = after_reset(read_csv(session_dir
                                         / entry["csv_spectrum"]),
                                "hw_time_sec")
    bar_names = [k for k in spectrum_rows[0] if k.endswith("Hz")]
    data["bar_hz"] = np.array([float(k[:-2]) for k in bar_names])
    data["spec_t"] = read_epoch(spectrum_rows)
    data["spec_hw"] = read_column(spectrum_rows, "hw_time_sec")
    data["spec"] = np.array([[float(r[k]) for k in bar_names]
                             for r in spectrum_rows])
    return data


def windows(entry, host_time_sec, hw_time_sec):
    if not entry["t_play"]:
        return (np.zeros(len(host_time_sec), bool),
                hw_time_sec >= FLOOR_START_SEC)
    t_rel = host_time_sec - float(entry["t_play"])
    signal_sec = float(entry["signal_sec"])
    on = (t_rel >= ON_START_SEC) & (t_rel < signal_sec - ON_STOP_MARGIN_SEC)
    off = ((hw_time_sec >= FLOOR_START_SEC) & (t_rel >= OFF_START_SEC)
           & (t_rel < OFF_STOP_SEC))
    return on, off


def ks_distance(a, b):
    values = np.union1d(a, b)
    cdf_a = np.searchsorted(np.sort(a), values, side="right") / len(a)
    cdf_b = np.searchsorted(np.sort(b), values, side="right") / len(b)
    return float(np.abs(cdf_a - cdf_b).max())


def wilson_interval(k, n):
    if n == 0:
        return np.nan, np.nan
    p = k / n
    z2 = WILSON_Z ** 2
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = (WILSON_Z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
            / (1 + z2 / n))
    return max(0.0, centre - half), min(1.0, centre + half)


def binomial_tail(k, n, p):
    return 1.0 - sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i)
                     for i in range(k))


def to_db(power):
    return 10.0 * np.log10(np.maximum(power, 1e-12))


def settle_ms(data):
    floor_mask = data["hw"] >= FLOOR_START_SEC
    if not floor_mask.any():
        return np.nan
    early = np.nonzero(data["hw"] <= SETTLE_SHOW_SEC)[0]
    peak_index = early[np.argmax(data["time"][early])] if early.size else 0
    limit = np.percentile(data["time"][floor_mask], 90)
    settled = np.nonzero((data["time"] <= limit)
                         & (np.arange(len(data["hw"])) > peak_index))[0]
    return data["hw"][settled[0]] * 1000.0 if settled.size else np.nan


def find_entries(entries, phase, test=None):
    found = [e for e in entries if e["phase"] == phase
             and (test is None or e["test"] == test)
             and e["status"] == "OK"]
    return found if test is None else (found[-1] if found else None)


def quantile_limit(reference, alpha):
    ordered = np.sort(reference)
    values = np.unique(ordered)
    above = 1.0 - np.searchsorted(ordered, values, side="right") / len(ordered)
    limit = float(values[np.nonzero(above <= alpha)[0][0]])
    alpha_emp = float(np.mean(reference > limit))
    return limit, alpha_emp, alpha_emp if alpha_emp > 0 else 1.0 / len(ordered)


def threshold(session_dir, entries):
    entry_s0 = find_entries(entries, "2", "S0")
    entry_b = find_entries(entries, "1", "B")
    if entry_s0 is None:
        return None
    data_s0 = load_fft(session_dir, entry_s0)
    s0 = data_s0["mid"][data_s0["hw"] >= FLOOR_START_SEC]
    check = {"t_b": np.nan, "k_s0": 0, "n_s0": len(s0), "p_s0": np.nan,
             "equivalent": False}
    if entry_b:
        data_b = load_dwt(session_dir, entry_b)
        reference_b = data_b["mid"][data_b["hw"] >= FLOOR_START_SEC]
        t_b, _, alpha_b = quantile_limit(reference_b, ALPHA_MAIN)
        k_s0 = int(np.sum(s0 > t_b))
        p_s0 = binomial_tail(k_s0, len(s0), alpha_b)
        check.update(t_b=t_b, k_s0=k_s0, p_s0=p_s0, alpha_b=alpha_b,
                     equivalent=p_s0 >= FLAG_P)
    if check["equivalent"]:
        reference, alpha, source = reference_b, ALPHA_MAIN, "B (firmware A)"
    else:
        reference, alpha, source = s0, ALPHA_BACKUP, "S0 (firmware B)"
    t_mid, alpha_emp, alpha_test = quantile_limit(reference, alpha)
    check.update(source=source, alpha=alpha, t_mid=t_mid,
                 alpha_emp=alpha_emp, alpha_test=alpha_test,
                 n_ref=len(reference))
    return check


def detection(data, entry, limit):
    on, off = windows(entry, data["t"], data["hw"])
    x_on, x_off = data["mid"][on], data["mid"][off]
    k_on, k_off = int(np.sum(x_on > limit["t_mid"])), int(np.sum(
        x_off > limit["t_mid"]))
    pd = k_on / len(x_on) if len(x_on) else np.nan
    p_fa = binomial_tail(k_off, len(x_off), limit["alpha_test"])
    p_on, p_off = np.mean(x_on ** 2), np.mean(x_off ** 2)
    snr = 10.0 * np.log10((p_on - p_off) / p_off) if p_on > p_off else np.nan
    level = 10.0 * np.log10(p_on - p_off) if p_on > p_off else np.nan
    snr_median = (10.0 * np.log10((np.median(x_on) ** 2
                                   - np.median(x_off) ** 2)
                                  / np.median(x_off) ** 2)
                  if np.median(x_on) > np.median(x_off) else np.nan)
    pd_low, pd_high = wilson_interval(k_on, len(x_on))
    return {"n_on": len(x_on), "k_on": k_on, "pd": pd, "pd_low": pd_low,
            "pd_high": pd_high, "detected": pd >= PD_DETECT,
            "n_off": len(x_off), "k_off": k_off, "p_fa": p_fa,
            "flag": p_fa < FLAG_P, "snr": snr, "snr_med": snr_median,
            "level": level, "clip_on": int(np.sum(data["clip"][on] > 0)),
            "mid_on": np.median(x_on) if len(x_on) else np.nan,
            "mid_off": np.median(x_off) if len(x_off) else np.nan}


def mean_spectrum(data, mask_t):
    spectrum_rows = data["spec"][mask_t]
    if not len(spectrum_rows):
        return np.full(data["spec"].shape[1], np.nan)
    return to_db(np.mean(10.0 ** (spectrum_rows / 10.0), axis=0))


def spectrum_windows(data, entry):
    return windows(entry, data["spec_t"], data["spec_hw"])


def find_bar(freq_hz):
    return int(round(freq_hz / BIN_WIDTH_HZ)) // 4


def harmonic_levels(data, entry):
    on, off = spectrum_windows(data, entry)
    p_on = 10.0 ** (mean_spectrum(data, on) / 10.0)
    p_off = 10.0 ** (mean_spectrum(data, off) / 10.0)
    excess = np.maximum(p_on - p_off, 1e-12)
    levels = []
    for n in HARMONICS:
        bar_index = find_bar(n * 1000)
        levels.append(to_db(excess[max(bar_index - 1, 0):bar_index + 2].sum()))
    return [(n, level - levels[0], -20.0 * np.log10(n))
            for n, level in zip(HARMONICS, levels)]


def step_levels(data, entry):
    t_rel = data["t"] - float(entry["t_play"])
    _, off = windows(entry, data["t"], data["hw"])
    floor_db = 20.0 * np.log10(np.median(data["low"][off]))
    steps = []
    for i, nominal in enumerate(STEP_DBFS):
        mask = ((t_rel >= i * STEP_SEC + STEP_MARGIN_SEC)
                & (t_rel < (i + 1) * STEP_SEC - STEP_MARGIN_SEC))
        level = 20.0 * np.log10(np.median(data["low"][mask]))
        clips = int(np.sum(data["clip"][mask] > 0))
        steps.append((nominal, level, clips))
    used_steps = [(a, b) for a, b, c in steps if b > floor_db + STEP_USE_DB
                  and c == 0]
    slope = (np.polyfit(*zip(*used_steps), 1)[0] if len(used_steps) >= 2
             else np.nan)
    return steps, slope, floor_db


def run_report(session_dir, entries, test):
    entry = [e for e in entries if e["test"] == test][-1]
    data = load_fft(session_dir, entry)
    on, off = windows(entry, data["t"], data["hw"])
    print(f"\nFILE          : {session_dir / entry['csv_main']}")
    print(f"TEST          : {test} | {entry['signal']} | "
          f"d = {entry['distance_m'] or '-'} m | volume {entry['volume']}")
    print("\n1. INTEGRITY")
    print(f"   DURATION   : {data['hw'][-1] - data['hw'][0]:.1f} s "
          f"({len(data['hw'])} frames)")
    print(f"   LOST/LATE  : {int(data['lost'][-1])} / "
          f"{int(data['late'][-1])}")
    print(f"   CLIP       : {int(np.sum(data['clip'] > 0))} frames "
          f"({int(np.sum(data['clip'][on] > 0))} with signal)")
    print(f"   FRAMES     : {int(on.sum())} with signal, "
          f"{int(off.sum())} silence")
    print("\n2. BANDS (median silence -> signal)")
    for band in ("low", "mid", "ultra"):
        quiet = np.median(data[band][off])
        if not on.any():
            print(f"   {band.upper():10} : {quiet:7.2f} "
                  f"[{np.percentile(data[band][off], 10):.2f}, "
                  f"{np.percentile(data[band][off], 90):.2f}]")
            continue
        loud = np.median(data[band][on])
        print(f"   {band.upper():10} : {quiet:7.2f} -> {loud:7.2f} "
              f"({20.0 * np.log10(loud / quiet):+.1f} dB)")
    s_on, s_off = spectrum_windows(data, entry)
    if s_on.any():
        excess = mean_spectrum(data, s_on) - mean_spectrum(data, s_off)
        bar_index = int(np.nanargmax(mean_spectrum(data, s_on)))
        print(f"   PEAK BAR   : {data['bar_hz'][bar_index]:.0f} Hz, "
              f"{excess[bar_index]:+.1f} dB over silence")
    if entry["signal"].startswith("square"):
        print("\n3. HARMONICS (level vs fundamental, measured | theory)")
        for n, relative_db, theory_db in harmonic_levels(data, entry):
            print(f"   {n * 1000:6d} Hz  : {relative_db:+6.1f} dB | "
                  f"{theory_db:+6.1f} dB")
    if entry["signal"].startswith("steps"):
        steps, slope, floor_db = step_levels(data, entry)
        print(f"\n3. STEPS (LOW band, floor {floor_db:.1f} dB re 1 code)")
        for nominal, level, clips in steps:
            print(f"   {nominal:+6.1f} dBFS : {level:6.1f} dB | "
                  f"clip {clips} frames")
        print(f"   SLOPE      : {slope:.3f} dB/dB (ideal 1.000)")
    limit = threshold(session_dir, entries)
    if entry["signal"].startswith("noise") and limit:
        result = detection(data, entry, limit)
        print(f"\n3. DETECTION (MID > T = {limit['t_mid']:.2f}, "
              f"{limit['source']}, alpha {limit['alpha_emp']:.4f})")
        print(f"   PD         : {result['pd']:.3f} [{result['pd_low']:.3f}, "
              f"{result['pd_high']:.3f}] "
              f"({result['k_on']}/{result['n_on']}) -> "
              f"{'DETECTED' if result['detected'] else 'NOT DETECTED'}")
        print(f"   FALSE ALARM: {result['k_off']}/{result['n_off']} frames, "
              f"p = {result['p_fa']:.4f}"
              f"{' -> NOISY ROOM' if result['flag'] else ''}")
        print(f"   SNR        : {result['snr']:.1f} dB (median "
              f"{result['snr_med']:.1f} dB) | clip {result['clip_on']} frames")


def format_cell(value, digits=2):
    if isinstance(value, str):
        return value
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "-"
    if isinstance(value, (bool, np.bool_)):
        return "yes" if value else "no"
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    return f"{value:.{digits}f}"


def tex_cell(text):
    try:
        float(text)
        text = text.replace(".", ",")
    except ValueError:
        pass
    return text.replace("_", "\\_").replace("%", "\\%")


def write_table(session_dir, name, header, rows):
    folder = session_dir / "tables"
    folder.mkdir(exist_ok=True)
    cells = [[format_cell(v) for v in row] for row in rows]
    with open(folder / f"{name}.csv", "w", newline="") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(header)
        writer.writerows(cells)
    with open(folder / f"{name}.tex", "w") as tex_file:
        tex_file.write(" & ".join(tex_cell(h) for h in header) + " \\\\\n")
        for row in cells:
            tex_file.write(" & ".join(tex_cell(c) for c in row) + " \\\\\n")
    print(f"\nTABLE {name}")
    widths = [max(len(h), *(len(r[i]) for r in cells))
              for i, h in enumerate(header)]
    print("  ".join(h.rjust(w) for h, w in zip(header, widths)))
    for row in cells:
        print("  ".join(c.rjust(w) for c, w in zip(row, widths)))


def format_comma(value, position):
    return f"{value:g}".replace(".", ",")


def save_figure(session_dir, figure, name):
    folder = session_dir / "figures"
    folder.mkdir(exist_ok=True)
    for ax_panel in figure.axes:
        for axis, scale in ((ax_panel.xaxis, ax_panel.get_xscale()),
                            (ax_panel.yaxis, ax_panel.get_yscale())):
            labels = axis.get_ticklabels()
            if scale == "linear" and not (labels and labels[0].get_text()):
                axis.set_major_formatter(
                    mpl.ticker.FuncFormatter(format_comma))
    figure.tight_layout(pad=0.4, w_pad=1.2, h_pad=0.8)
    figure.savefig(folder / f"{name}.pdf")
    figure.savefig(folder / f"{name}.png")
    plt.close(figure)
    print(f"[PLOT]  Figure export --> {folder / name}.pdf / .png")


def panel_labels(axes):
    for ax_panel, label in zip(axes, "abcd"):
        ax_panel.text(-0.18, 1.04, label, transform=ax_panel.transAxes,
                      fontsize=7, fontweight="bold", va="bottom")


def phase_1(session_dir, entries):
    runs = [(e["test"], e, load_dwt(session_dir, e))
            for e in find_entries(entries, "1")]
    if not runs:
        return
    rows = []
    for test, entry, data in runs:
        floor_mask = data["hw"] >= FLOOR_START_SEC
        rows.append([test, entry["start"], data["block_size"],
                     data["hw"][-1] - data["hw"][0], len(data["hw"]),
                     int(data["lost"][-1]), int(data["late"][-1]),
                     int(np.sum(data["clip"] > 0)), round(settle_ms(data)),
                     np.median(data["time"][floor_mask]),
                     np.median(data["low"][floor_mask]),
                     np.median(data["mid"][floor_mask]),
                     np.median(data["ultra"][floor_mask]),
                     round(np.median(data["cyc"])), data["load"].max()])
    write_table(session_dir, "phase1_noise_warmup",
                ["test", "start", "N", "duration_s", "frames", "lost",
                 "late", "clip_frames", "settle_ms", "sigma", "A_L", "A_M",
                 "A_U", "cycles", "load_max_pct"], rows)
    figure, (ax_a, ax_b, ax_c) = plt.subplots(1, 3,
                                              figsize=(FIG_WIDTH_IN, 2.0))
    shades = [WONG["vermillion"], WONG["blue"], WONG["sky_blue"],
              WONG["black"]]
    for (test, entry, data), color in zip(runs, shades):
        floor_median = np.median(data["time"][data["hw"] >= FLOOR_START_SEC])
        keep = data["hw"] <= SETTLE_SHOW_SEC
        excess = 20.0 * np.log10(data["time"][keep] / floor_median)
        start = "Freddo" if entry["start"] == "cold" else "SWD"
        ax_a.step(np.r_[0.0, data["hw"][keep]] * 1000.0,
                  np.r_[excess[0], excess], where="pre", color=color,
                  label=f"{test} ({start})")
    ax_a.axhspan(-3, 3, color=WONG["sky_blue"], alpha=0.2, lw=0)
    ax_a.set_xlabel("Tempo dall'Avvio (ms)")
    ax_a.set_ylabel("Sopra il Fondo (dB)")
    ax_a.legend(loc="upper right")
    for i, (test, entry, data) in enumerate(runs):
        floor_mask = data["hw"] >= FLOOR_START_SEC
        for j, band in enumerate(("time", "low", "mid", "ultra")):
            values = data[band][floor_mask]
            median = np.median(values)
            ax_b.errorbar(j + (i - 1.5) * 0.15, median,
                          yerr=[[median - np.percentile(values, 10)],
                                [np.percentile(values, 90) - median]],
                          fmt="o", ms=2, color=shades[i], elinewidth=0.5,
                          capsize=0)
    ax_b.set_xticks(range(4))
    ax_b.set_xticklabels(["Totale", "Bassa", "Media", "Ultra"])
    ax_b.set_ylabel("Fondo (Codici ADC RMS)")
    ax_b.set_ylim(bottom=0)
    long_run = runs[-1][2]
    window_frames = max(1, int(round(1.0
                                     / np.median(np.diff(long_run["hw"])))))
    keep = long_run["hw"] >= FLOOR_START_SEC
    for band in ("time", "low", "mid", "ultra"):
        values = long_run[band][keep]
        smooth = np.array([np.median(values[max(0, i - window_frames):i + 1])
                           for i in range(len(values))])
        ax_c.plot(long_run["hw"][keep] / 60.0, smooth,
                  color=WONG[BAND_COLORS[band]], label=BAND_NAMES[band])
    ax_c.set_yscale("log")
    ax_c.set_xlabel(f"Tempo in {runs[-1][0]} (min)")
    ax_c.set_ylabel("Mediana Mobile 1 s (Codici)")
    ax_c.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=4)
    panel_labels((ax_a, ax_b, ax_c))
    save_figure(session_dir, figure, "fig_phase1_noise_warmup")


def phase_2(session_dir, entries):
    runs = {e["test"]: (e, load_fft(session_dir, e))
            for e in find_entries(entries, "2")}
    if not runs:
        return
    rows = []
    for test, (entry, data) in runs.items():
        on, off = windows(entry, data["t"], data["hw"])
        cells = [test, entry["signal"], len(data["hw"]),
                 int(data["lost"][-1]), int(data["late"][-1]),
                 int(np.sum(data["clip"][on] > 0))]
        for band in ("low", "mid", "ultra"):
            quiet = np.median(data[band][off])
            loud = np.median(data[band][on]) if on.any() else np.nan
            cells += [quiet, loud, 20.0 * np.log10(loud / quiet)]
        rows.append(cells)
    write_table(session_dir, "phase2_known_signals",
                ["test", "signal", "frames", "lost", "late", "clip_on",
                 "L_off", "L_on", "L_dB", "M_off", "M_on", "M_dB", "U_off",
                 "U_on", "U_dB"], rows)
    if "S2" in runs:
        write_table(session_dir, "phase2_square_harmonics",
                    ["harmonic_hz", "measured_db", "theory_db"],
                    [[n * 1000, relative_db, theory_db]
                     for n, relative_db, theory_db
                     in harmonic_levels(runs["S2"][1], runs["S2"][0])])
    if "S4" in runs:
        steps, slope, floor_db = step_levels(runs["S4"][1], runs["S4"][0])
        write_table(session_dir, "phase2_steps",
                    ["nominal_dbfs", "measured_db", "clip_frames"],
                    [list(s) for s in steps])
        print(f"   SLOPE      : {slope:.3f} dB/dB (ideal 1.000)")
    figure, axes = plt.subplots(1, 4, figsize=(FIG_WIDTH_IN, 1.9))
    ax_a, ax_b, ax_c, ax_d = axes
    for test, color in (("S0", "black"), ("S1", "blue"), ("S2", "orange")):
        if test in runs:
            entry, data = runs[test]
            s_on, s_off = spectrum_windows(data, entry)
            mask = s_on if s_on.any() else s_off
            ax_a.plot(data["bar_hz"] / 1000.0, mean_spectrum(data, mask),
                      color=WONG[color], label=test)
    ax_a.set_xlim(0, 25)
    ax_a.set_xlabel("Frequenza (kHz)")
    ax_a.set_ylabel("Livello Barra (dB re 1 Codice)")
    ax_a.legend(loc="upper right")
    if "S3" in runs:
        entry, data = runs["S3"]
        t_rel = data["spec_t"] - float(entry["t_play"])
        keep = (t_rel > -1.0) & (t_rel < float(entry["signal_sec"]) + 1.0)
        mesh = ax_b.pcolormesh(t_rel[keep], data["bar_hz"] / 1000.0,
                               data["spec"][keep].T, shading="nearest",
                               cmap="viridis", rasterized=True)
        figure.colorbar(mesh, ax=ax_b, pad=0.02).set_label("dB re 1 Codice")
        ax_b.set_ylim(0, 25)
        ax_b.set_xlabel("Tempo dall'Inizio dello Sweep (s)")
        ax_b.set_ylabel("Frequenza (kHz)")
    if "S4" in runs:
        steps, slope, floor_db = step_levels(runs["S4"][1], runs["S4"][0])
        nominal = np.array([s[0] for s in steps])
        measured = np.array([s[1] for s in steps])
        clipped = np.array([s[2] > 0 for s in steps])
        ax_c.plot(nominal, measured, "o-", ms=2.5, color=WONG["blue"],
                  label="Misurato")
        ax_c.plot(nominal[clipped], measured[clipped], "o", ms=3.5,
                  mfc="none", color=WONG["vermillion"], label="Saturo")
        top = measured[~clipped][-1] if (~clipped).any() else measured[-1]
        top_nominal = (nominal[~clipped][-1] if (~clipped).any()
                       else nominal[-1])
        ax_c.plot(nominal, top + nominal - top_nominal, ":",
                  color=WONG["black"], label="Pendenza 1")
        ax_c.axhline(floor_db, color=WONG["black"], lw=0.4, ls="--")
        ax_c.set_xlabel("Livello Emesso (dBFS)")
        ax_c.set_ylabel("Banda Bassa (dB re 1 Codice)")
        ax_c.legend(loc="upper left")
    if "S5" in runs:
        entry, data = runs["S5"]
        s_on, s_off = spectrum_windows(data, entry)
        ax_d.plot(data["bar_hz"] / 1000.0, mean_spectrum(data, s_off),
                  color=WONG["black"], label="Silenzio")
        ax_d.plot(data["bar_hz"] / 1000.0, mean_spectrum(data, s_on),
                  color=WONG["green"], label="Rumore 4,5-15 kHz")
        ax_d.axvspan(4.5, 15, color=WONG["green"], alpha=0.1, lw=0)
        ax_d.set_xlim(0, 25)
        ax_d.set_xlabel("Frequenza (kHz)")
        ax_d.set_ylabel("Livello Barra (dB re 1 Codice)")
        ax_d.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2)
    panel_labels(axes)
    save_figure(session_dir, figure, "fig_phase2_known_signals")


def phase_3(session_dir, entries):
    runs = [(e, load_dwt(session_dir, e)) for e in find_entries(entries, "3")]
    if not runs:
        return
    rows = []
    for entry, data in runs:
        floor_mask = data["hw"] >= FLOOR_START_SEC
        n = data["block_size"]
        board_sec = data["hw"][-1]
        rows.append([entry["test"], n, int(entry["frame_blocks"]),
                     entry["build"], len(data["hw"]), board_sec,
                     data["lag"], int(data["lost"][-1]),
                     int(data["late"][-1]), data["lost"][-1] / board_sec,
                     data["late"][-1] / board_sec,
                     int(np.sum(data["clip"] > 0)),
                     round(np.median(data["cyc"])), round(data["cyc"].max()),
                     np.median(data["cyc"]) / n, np.median(data["load"]),
                     data["load"].max(), round(settle_ms(data)),
                     np.median(data["mid"][floor_mask])])
    write_table(session_dir, "phase3_limits",
                ["config", "N", "frame_blocks", "build", "frames",
                 "board_s", "host_lag_s", "lost", "late", "lost_per_s",
                 "late_per_s", "clip_frames", "cycles_median", "cycles_max",
                 "cycles_per_sample", "load_median_pct", "load_max_pct",
                 "settle_ms", "A_M"], rows)
    figure, (ax_a, ax_b, ax_c) = plt.subplots(1, 3,
                                              figsize=(FIG_WIDTH_IN, 2.0))
    groups = (("Debug", "4", "blue", "Debug, 4 Blocchi"),
              ("Debug", "1", "orange", "Debug, 1 Blocco"),
              ("Release", "4", "green", "Release, 4 Blocchi"))
    for build, blocks, color, label in groups:
        group_runs = [(entry, data) for entry, data in runs
                      if entry["build"] == build
                      and entry["frame_blocks"] == blocks]
        if not group_runs:
            continue
        n = np.array([data["block_size"] for _, data in group_runs])
        order = np.argsort(n)
        cycles_per_sample = np.array([np.median(d["cyc"]) / d["block_size"]
                                      for _, d in group_runs])
        load = np.array([d["load"].max() for _, d in group_runs])
        failure_rate = np.array([(d["lost"][-1] + d["late"][-1])
                                 / d["hw"][-1] for _, d in group_runs])
        ax_a.plot(n[order], cycles_per_sample[order], "o-", ms=2.5,
                  color=WONG[color], label=label)
        ax_b.plot(n[order], load[order], "o-", ms=2.5, color=WONG[color],
                  label=label)
        ax_c.plot(n[order], failure_rate[order] + 0.1, "o-", ms=2.5,
                  color=WONG[color], label=label)
    sizes = sorted({data["block_size"] for _, data in runs})
    for ax_panel in (ax_a, ax_b, ax_c):
        ax_panel.set_xscale("log", base=2)
        ax_panel.set_xticks(sizes)
        ax_panel.set_xticklabels([str(n) for n in sizes])
        ax_panel.minorticks_off()
        ax_panel.set_xlabel("Dimensione del Blocco N")
        ax_panel.legend(loc="best")
    ax_a.set_ylabel("Cicli per Campione")
    ax_b.axhline(100, color=WONG["vermillion"], ls=":", lw=0.5)
    ax_b.set_ylabel("Blocco più Lento (% del Blocco)")
    ax_c.set_yscale("log")
    ax_c.set_ylabel("(Persi + in Ritardo) al Secondo + 0,1")
    panel_labels((ax_a, ax_b, ax_c))
    save_figure(session_dir, figure, "fig_phase3_limits")


def phase_4(session_dir, entries):
    runs = [(e, load_fft(session_dir, e)) for e in find_entries(entries, "4")]
    limit = threshold(session_dir, entries)
    if limit is None:
        print("\nTHRESHOLD     : references missing (phase 1 or S0)")
        return
    print("\nTHRESHOLD")
    print(f"   S0 > T(B)  : {limit['k_s0']}/{limit['n_s0']} frames over "
          f"{limit['t_b']:.2f}, p = {limit['p_s0']:.4f} -> "
          f"{'EQUIVALENT' if limit['equivalent'] else 'NOT EQUIVALENT'}")
    print(f"   REFERENCE  : {limit['source']}, {limit['n_ref']} frames, "
          f"alpha {limit['alpha']}")
    print(f"   T (MID)    : {limit['t_mid']:.2f} codes, alpha_emp "
          f"{limit['alpha_emp']:.5f} (one false frame every "
          f"{0.04096 / max(limit['alpha_test'], 1e-9):.0f} s)")
    write_table(session_dir, "phase4_threshold",
                ["T_B", "k_S0", "n_S0", "p_S0", "equivalent", "reference",
                 "n_ref", "alpha", "T_mid", "alpha_emp"],
                [[limit["t_b"], limit["k_s0"], limit["n_s0"],
                  f"{limit['p_s0']:.4f}", limit["equivalent"],
                  limit["source"], limit["n_ref"], f"{limit['alpha']:.4f}",
                  limit["t_mid"], f"{limit['alpha_emp']:.5f}"]])
    if not runs:
        return
    results = []
    for entry, data in runs:
        result = detection(data, entry, limit)
        result["d"] = float(entry["distance_m"])
        results.append(result)
    results.sort(key=lambda r: r["d"])
    write_table(session_dir, "phase4_distance",
                ["distance_m", "n_on", "Pd", "Pd_low", "Pd_high", "detected",
                 "n_off", "k_off", "p_fa", "noisy", "SNR_dB", "SNR_med_dB",
                 "level_dB", "clip_on", "MID_on", "MID_off"],
                [[r["d"], r["n_on"], r["pd"], r["pd_low"], r["pd_high"],
                  r["detected"], r["n_off"], r["k_off"], f"{r['p_fa']:.4f}",
                  r["flag"], r["snr"], r["snr_med"], r["level"],
                  r["clip_on"], r["mid_on"], r["mid_off"]]
                 for r in results])
    distances_m = np.array([r["d"] for r in results])
    pd = np.array([r["pd"] for r in results])
    hit = np.nonzero(pd >= PD_DETECT)[0]
    if not hit.size:
        verdict = f"< {distances_m[0]:.1f} m"
    elif hit[-1] == len(distances_m) - 1:
        verdict = f">= {distances_m[-1]:.1f} m"
    else:
        i = hit[-1]
        step = distances_m[i + 1] - distances_m[i]
        d50 = distances_m[i] + (pd[i] - PD_DETECT) / (pd[i] - pd[i + 1]) * step
        verdict = f"{distances_m[i]:.1f} m (Pd = 0.5 at {d50:.2f} m)"
    level = np.array([r["level"] for r in results])
    ok = np.isfinite(level)
    slope = (np.polyfit(np.log10(distances_m[ok]), level[ok], 1)[0]
             if ok.sum() >= 2 else np.nan)
    print(f"\n   MAX DIST   : {verdict}")
    print(f"   SLOPE      : {slope:.1f} dB/decade (free field -20.0)")
    entry_s5 = find_entries(entries, "2", "S5")
    results_1m = [r for r in results if abs(r["d"] - 1.0) < 1e-6]
    if entry_s5 and results_1m:
        result_s5 = detection(load_fft(session_dir, entry_s5), entry_s5, limit)
        print(f"   REPEAT 1 m : S5 {result_s5['snr']:.1f} dB vs D100 "
              f"{results_1m[0]['snr']:.1f} dB")
    figure, (ax_a, ax_b, ax_c) = plt.subplots(1, 3,
                                              figsize=(FIG_WIDTH_IN, 2.0))
    pd_low = np.array([r["pd_low"] for r in results])
    pd_high = np.array([r["pd_high"] for r in results])
    ax_a.errorbar(distances_m, pd, yerr=[np.maximum(pd - pd_low, 0.0),
                                         np.maximum(pd_high - pd, 0.0)],
                  fmt="o-", ms=2.5, color=WONG["blue"], elinewidth=0.5,
                  capsize=0)
    ax_a.axhline(PD_DETECT, color=WONG["vermillion"], ls=":", lw=0.5)
    ax_a.set_ylim(-0.02, 1.02)
    ax_a.set_xlabel("Distanza (m)")
    ax_a.set_ylabel("Probabilità di Rilevazione Pd")
    snr = np.array([r["snr"] for r in results])
    ax_b.plot(distances_m, snr, "o", ms=2.5, color=WONG["blue"],
              label="SNR Misurato")
    if np.isfinite(slope):
        fit = np.polyfit(np.log10(distances_m[ok]), level[ok], 1)
        offset = np.nanmedian(level[ok] - snr[ok])
        ax_b.plot(distances_m,
                  np.polyval(fit, np.log10(distances_m)) - offset, ":",
                  color=WONG["black"],
                  label=f"Retta {slope:.1f} dB/Decade")
    ax_b.set_xscale("log")
    tick_marks = [x for x in distances_m
                  if x in (0.5, 1.0, 2.0, 3.0, 4.0, 5.0)]
    ax_b.set_xticks(tick_marks)
    ax_b.set_xticklabels([f"{x:g}".replace(".", ",") for x in tick_marks])
    ax_b.minorticks_off()
    ax_b.set_xlabel("Distanza (m)")
    ax_b.set_ylabel("SNR Banda Media (dB)")
    ax_b.legend(loc="upper right")
    ax_c.plot(distances_m, [r["mid_on"] for r in results], "o-", ms=2.5,
              color=WONG["green"], label="Con Segnale")
    ax_c.plot(distances_m, [r["mid_off"] for r in results], "o-", ms=2.5,
              color=WONG["black"], label="Silenzio")
    ax_c.axhline(limit["t_mid"], color=WONG["vermillion"], ls=":", lw=0.5,
                 label="Soglia T")
    ax_c.set_ylim(bottom=0)
    ax_c.set_xlabel("Distanza (m)")
    ax_c.set_ylabel("Banda Media, Mediana (Codici)")
    ax_c.legend(loc="upper right")
    panel_labels((ax_a, ax_b, ax_c))
    save_figure(session_dir, figure, "fig_phase4_distance")


mode = sys.argv[1] if len(sys.argv) > 1 else "session"
session_dir = Path(sys.argv[2]).resolve()
session_entries = read_csv(session_dir / "session.csv")
if mode == "run":
    run_report(session_dir, session_entries, sys.argv[3])
else:
    print(f"\nSESSION       : {session_dir}")
    for phase_function in (phase_1, phase_2, phase_3, phase_4):
        phase_function(session_dir, session_entries)
