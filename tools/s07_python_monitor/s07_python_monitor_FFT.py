import sys
import re
import csv
from pathlib import Path
from datetime import datetime
from collections import deque
import numpy as np
import serial
import serial.tools.list_ports
import matplotlib as mpl
import matplotlib.pyplot as plt
import matplotlib.animation as animation

BAUD_RATE = 921600
FS_HZ = 200000
BLOCK_SIZE = 2048
FRAME_BLOCKS = 4
BLOCK_TIME_SEC = BLOCK_SIZE / FS_HZ
FRAME_TIME_SEC = FRAME_BLOCKS * BLOCK_TIME_SEC
BIN_WIDTH_HZ = FS_HZ / BLOCK_SIZE
LOW_LAST_BIN = 40
MID_LAST_BIN = 204
ULTRA_LAST_BIN = 819
BINS_PER_BAR = 4
SPECTRUM_BARS = ULTRA_LAST_BIN // BINS_PER_BAR + 1

BAR_EDGES_HZ = np.array([0.5 * BIN_WIDTH_HZ]
                        + [(BINS_PER_BAR * j - 0.5) * BIN_WIDTH_HZ
                           for j in range(1, SPECTRUM_BARS + 1)])
BAR_CENTRES_HZ = 0.5 * (BAR_EDGES_HZ[:-1] + BAR_EDGES_HZ[1:])
LOW_EDGE_KHZ = (LOW_LAST_BIN + 0.5) * BIN_WIDTH_HZ / 1000.0
MID_EDGE_KHZ = (MID_LAST_BIN + 0.5) * BIN_WIDTH_HZ / 1000.0
LEVEL_MIN_DB = -40.0
LEVEL_MAX_DB = 87.5

PLOT_WINDOW_SEC = 16.0
MAX_POINTS = int(PLOT_WINDOW_SEC / FRAME_TIME_SEC) + 50
CONSOLE_PRINT_EVERY = 10

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

WONG = {
    "black": "#000000", "orange": "#E69F00", "sky_blue": "#56B4E9",
    "green": "#009E73", "yellow": "#F0E442", "blue": "#0072B2",
    "vermillion": "#D55E00", "purple": "#CC79A7",
}
mpl.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
    "font.size": 7,
    "axes.labelsize": 7,
    "xtick.labelsize": 6,
    "ytick.labelsize": 6,
    "legend.fontsize": 6,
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
    "lines.linewidth": 1.0,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "figure.dpi": 150,
    "savefig.dpi": 450,
    "keymap.home": ["h", "home"],
    "keymap.save": [],
})
FIG_WIDTH_IN = 183 / 25.4


def search_serial_port():
    ports = list(serial.tools.list_ports.comports())
    for p in ports:
        if any(k in p.device.lower() or k in (p.description or "").lower()
               for k in ["usbmodem", "stlink", "st-link"]):
            return p.device
    if ports:
        return ports[0].device
    raise RuntimeError("ERROR: check the connection to the STLINK")


def decode_spectrum(hex_text):
    codes = np.frombuffer(bytes.fromhex(hex_text), dtype=np.uint8)
    return codes / 2.0 + LEVEL_MIN_DB


SERIAL_PORT = sys.argv[1] if len(sys.argv) > 1 else search_serial_port()

REGEX_HEADER = re.compile(
    r"FS (\d+) Hz \| BLOCK (\d+) \| BIN (\d+\.\d+) Hz \| FFT INIT (\d+)"
)
REGEX_BANDS = re.compile(
    r"LOW (\d+\.\d+) \| MID (\d+\.\d+) \| ULTRA (\d+\.\d+)"
    r" \| peak (\d+(?:\.\d+)?) Hz \| U/L ([+-]\d+\.\d+) dB"
    r" \| lost (\d+) \| late (\d+) \| clip (\d+) \| blk (\d+)"
)
REGEX_SPECTRUM = re.compile(r"SPEC ([0-9A-F]{%d})" % (2 * SPECTRUM_BARS))
REGEX_CHECK = re.compile(r"CHECK (.+)")

history_time = deque(maxlen=MAX_POINTS)
history_rms_low = deque(maxlen=MAX_POINTS)
history_rms_mid = deque(maxlen=MAX_POINTS)
history_rms_ultra = deque(maxlen=MAX_POINTS)

spectrum_now = np.full(SPECTRUM_BARS, LEVEL_MIN_DB)
spectrum_hold = np.full(SPECTRUM_BARS, LEVEL_MIN_DB)
state = {"blk": 0, "peak": 0.0, "ul": 0.0, "lost": 0, "late": 0,
         "clip": 0, "check": "", "spec_ok": False}
frame_count = 0
figure_count = 0
rx_buffer = ""

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bands_path = DATA_DIR / f"s07_bands_{stamp}.csv"
spectrum_path = DATA_DIR / f"s07_spectrum_{stamp}.csv"
bands_file = open(bands_path, mode="w", newline="")
spectrum_file = open(spectrum_path, mode="w", newline="")
bands_writer = csv.writer(bands_file)
spectrum_writer = csv.writer(spectrum_file)
bands_writer.writerow([
    "timestamp", "hw_block_idx", "hw_time_sec", "low_rms", "mid_rms",
    "ultra_rms", "peak_hz", "ul_db", "lost", "late", "clip",
])
spectrum_writer.writerow(
    ["timestamp", "hw_block_idx", "hw_time_sec"]
    + [f"{f:.1f}Hz" for f in BAR_CENTRES_HZ]
)

print("\n" + "=" * 70)
print(f" SERIAL PORT   : {SERIAL_PORT} @ {BAUD_RATE} baud")
print(f" TIMING        : {FRAME_BLOCKS} blocks/frame -> "
      f"{FRAME_TIME_SEC * 1000:.2f} ms ({1 / FRAME_TIME_SEC:.2f} Hz)")
print(f" TIME AXIS     : hw_time = blk x {BLOCK_TIME_SEC * 1000:.2f} ms "
      f"(end of window, HSE crystal)")
print(f" SPECTRUM      : {SPECTRUM_BARS} bars x "
      f"{BINS_PER_BAR * BIN_WIDTH_HZ:.3f} Hz, "
      f"{BAR_EDGES_HZ[0]:.1f}-{BAR_EDGES_HZ[-1]:.1f} Hz")
print(f" BANDS CSV     : {bands_path}")
print(f" SPECTRUM CSV  : {spectrum_path}")
print(" KEYS          : 'r' reset max hold | 'e' export figure (PDF + PNG)")
print("=" * 70 + "\n")

ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=0, exclusive=True)
ser.reset_input_buffer()

figure, (ax_t, ax_f) = plt.subplots(2, 1, figsize=(FIG_WIDTH_IN, 5.0))

line_low, = ax_t.plot([], [], drawstyle="steps-pre", color=WONG["blue"],
                      label="Low (0.1-3.9 kHz)")
line_mid, = ax_t.plot([], [], drawstyle="steps-pre", color=WONG["green"],
                      label="Mid (4.0-19.9 kHz)")
line_ultra, = ax_t.plot([], [], drawstyle="steps-pre",
                        color=WONG["vermillion"],
                        label="Ultra (20.0-80.0 kHz)")
ax_t.set_yscale("log")
ax_t.set_xlabel("Hardware Time (s)")
ax_t.set_ylabel("Band RMS (ADC Codes)")
ax_t.legend(loc="upper left", ncol=3)

edges_khz = BAR_EDGES_HZ / 1000.0
step_hold = ax_f.stairs(spectrum_hold, edges_khz, color=WONG["sky_blue"],
                        lw=0.8, label="Max Hold")
step_now = ax_f.stairs(spectrum_now, edges_khz, color=WONG["black"],
                       lw=0.8, label=f"Live ({FRAME_TIME_SEC * 1000:.2f} ms "
                                     f"Window)")
for edge_khz in (LOW_EDGE_KHZ, MID_EDGE_KHZ):
    ax_f.axvline(edge_khz, color=WONG["black"], linestyle=":", lw=0.5)
ax_f.text(LOW_EDGE_KHZ / 2, LEVEL_MAX_DB - 4, "Low", ha="center")
ax_f.text((LOW_EDGE_KHZ + MID_EDGE_KHZ) / 2, LEVEL_MAX_DB - 4, "Mid",
          ha="center")
ax_f.text((MID_EDGE_KHZ + edges_khz[-1]) / 2, LEVEL_MAX_DB - 4, "Ultra",
          ha="center")
ax_f.set_xlim(0, edges_khz[-1])
ax_f.set_ylim(LEVEL_MIN_DB, LEVEL_MAX_DB)
ax_f.set_xlabel("Frequency (kHz)")
ax_f.set_ylabel("Bar Level (dB re 1 ADC Code)")
ax_f.legend(loc="upper right")

for ax_panel, panel_label in ((ax_t, "a"), (ax_f, "b")):
    ax_panel.text(-0.07, 1.02, panel_label, transform=ax_panel.transAxes,
                  fontsize=8, fontweight="bold", va="bottom")
figure.canvas.manager.set_window_title("STWIN.box S07 - Spectrum Monitor")


def on_key(event):
    global figure_count
    if event.key == "r":
        spectrum_hold[:] = LEVEL_MIN_DB
        step_hold.set_data(spectrum_hold)
    elif event.key == "e":
        figure_count += 1
        base = DATA_DIR / f"s07_figure_{stamp}_{figure_count:02d}"
        figure.savefig(f"{base}.pdf")
        figure.savefig(f"{base}.png")
        print(f"[PLOT]  Figure export --> {base}.pdf / .png")


figure.canvas.mpl_connect("key_press_event", on_key)


def update(frame):
    global frame_count, rx_buffer
    updated = False

    waiting = ser.in_waiting
    if waiting > 0:
        rx_buffer += ser.read(waiting).decode("utf-8", errors="ignore")
        if len(rx_buffer) > 32768:
            rx_buffer = rx_buffer[-8192:]
            first_newline = rx_buffer.find("\n")
            if first_newline != -1:
                rx_buffer = rx_buffer[first_newline + 1:]

    if "\n" not in rx_buffer:
        return line_low, line_mid, line_ultra, step_now, step_hold

    lines = rx_buffer.split("\n")
    rx_buffer = lines.pop()
    now = datetime.now().isoformat(timespec="milliseconds")

    for raw_line in lines:
        raw_line = raw_line.strip()
        if not raw_line:
            continue

        header_match = REGEX_HEADER.search(raw_line)
        if header_match:
            if (int(header_match.group(1)) != FS_HZ
                    or int(header_match.group(2)) != BLOCK_SIZE):
                print("[UART]  WARNING --> firmware FS/BLOCK differ from "
                      "the constants of this script")
            frame_count = 0
            state.update(blk=0, lost=0, late=0, clip=0, check="")
            history_time.clear()
            history_rms_low.clear()
            history_rms_mid.clear()
            history_rms_ultra.clear()
            spectrum_hold[:] = LEVEL_MIN_DB
            print(f"[UART]  {raw_line}")
            print("[UART]  BOARD RESET --> clean plot\n")
            continue

        spectrum_match = REGEX_SPECTRUM.search(raw_line)
        if spectrum_match:
            spectrum_now[:] = decode_spectrum(spectrum_match.group(1))
            np.maximum(spectrum_hold, spectrum_now, out=spectrum_hold)
            if not state["spec_ok"]:
                state["spec_ok"] = True
                print(f"[UART]  SPECTRUM STREAM ACTIVE "
                      f"({SPECTRUM_BARS} bars)\n")
            spectrum_writer.writerow(
                [now, state["blk"], f"{state['blk'] * BLOCK_TIME_SEC:.5f}"]
                + [f"{v:.1f}" for v in spectrum_now]
            )
            updated = True
            continue

        check_match = REGEX_CHECK.search(raw_line)
        if check_match:
            state["check"] = check_match.group(1)
            print(f"[UART]  {raw_line}")
            continue

        bands_match = REGEX_BANDS.search(raw_line)
        if bands_match:
            rms_low, rms_mid, rms_ultra, peak_hz, ratio_db = map(
                float, bands_match.groups()[:5])
            count_lost, count_late, frame_clip_count, blocks_done = map(
                int, bands_match.groups()[5:])
            hw_time_sec = blocks_done * BLOCK_TIME_SEC

            frame_count += 1
            if frame_count == 1 or frame_count % CONSOLE_PRINT_EVERY == 0:
                print(f"[UART]{hw_time_sec:8.3f} s | {raw_line}")
            if (count_lost > state["lost"] or count_late > state["late"]
                    or frame_clip_count > 0):
                print(f"[UART]  WARNING @ {hw_time_sec:.3f} s --> "
                      f"lost: {count_lost} | late: {count_late} | "
                      f"clip: {frame_clip_count}")
            state.update(blk=blocks_done, peak=peak_hz, ul=ratio_db,
                         lost=count_lost, late=count_late,
                         clip=frame_clip_count)

            history_time.append(hw_time_sec)
            history_rms_low.append(max(rms_low, 0.01))
            history_rms_mid.append(max(rms_mid, 0.01))
            history_rms_ultra.append(max(rms_ultra, 0.01))
            bands_writer.writerow([
                now, blocks_done, f"{hw_time_sec:.5f}", rms_low, rms_mid,
                rms_ultra, peak_hz, ratio_db, count_lost, count_late,
                frame_clip_count,
            ])
            updated = True
            continue

        print(f"[UART]  {raw_line}")

    if updated:
        bands_file.flush()
        spectrum_file.flush()
        step_now.set_data(spectrum_now)
        step_hold.set_data(spectrum_hold)
        if history_time:
            line_low.set_data(history_time, history_rms_low)
            line_mid.set_data(history_time, history_rms_mid)
            line_ultra.set_data(history_time, history_rms_ultra)
            t_latest = history_time[-1]
            ax_t.set_xlim(max(0.0, t_latest - PLOT_WINDOW_SEC),
                          max(PLOT_WINDOW_SEC, t_latest))
            top = max(max(history_rms_low), max(history_rms_mid),
                      max(history_rms_ultra))
            ax_t.set_ylim(0.1, max(top * 2.0, 20.0))
            check_text = f" | {state['check']}" if state["check"] else ""
            figure.canvas.manager.set_window_title(
                f"STWIN.box S07 - Spectrum Monitor | {t_latest:.2f} s | "
                f"peak {state['peak']:.0f} Hz | U/L {state['ul']:+.1f} dB | "
                f"lost {state['lost']} | late {state['late']} | "
                f"clip {state['clip']}{check_text}")

    return line_low, line_mid, line_ultra, step_now, step_hold


anime = animation.FuncAnimation(figure, update, interval=20,
                                cache_frame_data=False)
try:
    plt.tight_layout()
    plt.show()
except KeyboardInterrupt:
    print("\nSHUTDOWN")
finally:
    bands_file.close()
    spectrum_file.close()
    ser.close()
    print(f"DATASET location: {DATA_DIR}")
