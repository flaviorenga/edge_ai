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
SAMPLE_RATE_HZ = 200000
BLOCK_SAMPLES = 2048
USER_REPORT_BLOCKS = 2
BLOCK_TIME_SEC = BLOCK_SAMPLES / SAMPLE_RATE_HZ
WINDOW_TIME_SEC = USER_REPORT_BLOCKS * BLOCK_TIME_SEC

PLOT_WINDOW_SEC = 10.0
MAX_POINTS = int(PLOT_WINDOW_SEC / WINDOW_TIME_SEC) + 50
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


SERIAL_PORT = sys.argv[1] if len(sys.argv) > 1 else search_serial_port()

REGEX_HEADER = re.compile(
    r"FS (\d+) Hz \| BLOCK (\d+) \| BUFFER (\d+) \| BUDGET (\d+) cyc"
)
REGEX_CALIB = re.compile(
    r"FLOOR RMS (\d+\.\d+) \| THR RMS (\d+\.\d+) \| THR-LO (\d+\.\d+)"
)
REGEX_REPORT = re.compile(
    r"RMS-PK (\d+\.\d+) \| RMS-E (\d+\.\d+) \| events (\d+)"
    r" \| lost (\d+) \| late (\d+) \| clip (\d+) \| blk (\d+)"
)

history_time = deque(maxlen=MAX_POINTS)
history_peak = deque(maxlen=MAX_POINTS)
history_energy = deque(maxlen=MAX_POINTS)

calib_params = {"floor": 0.0, "thr_on": 0.0, "thr_off": 0.0}
state = {"lost": 0, "late": 0, "clip": 0, "events": 0}
report_count = 0
figure_count = 0
rx_buffer = ""

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
csv_path = DATA_DIR / f"s06_records_{stamp}.csv"
csv_file = open(csv_path, mode="w", newline="")
csv_writer = csv.writer(csv_file)
csv_writer.writerow([
    "timestamp", "hw_block_idx", "hw_time_sec", "rms_peak", "rms_energy",
    "events", "lost", "late", "clip", "floor_rms", "thr_on", "thr_off",
])

print("\n" + "=" * 70)
print(f" SERIAL PORT   : {SERIAL_PORT} @ {BAUD_RATE} baud")
print(f" TIMING        : {USER_REPORT_BLOCKS} blocks/report -> "
      f"{WINDOW_TIME_SEC * 1000:.2f} ms ({1 / WINDOW_TIME_SEC:.2f} Hz)")
print(f" TIME AXIS     : hw_time = blk x {BLOCK_TIME_SEC * 1000:.2f} ms "
      f"(end of window, HSE crystal)")
print(f" OUTPUT CSV    : {csv_path}")
print(" KEYS          : 'e' export figure (PDF + PNG)")
print("=" * 70 + "\n")

ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=0, exclusive=True)
ser.reset_input_buffer()

figure, ax = plt.subplots(figsize=(FIG_WIDTH_IN, 3.0))
line_peak, = ax.plot([], [], drawstyle="steps-pre", color=WONG["vermillion"],
                     label=f"RMS Peak per Window "
                           f"({USER_REPORT_BLOCKS} Blocks)")
line_energy, = ax.plot([], [], drawstyle="steps-pre", color=WONG["blue"],
                       label=f"RMS Energy per Window "
                             f"({WINDOW_TIME_SEC * 1000:.2f} ms)")
line_thr_on = ax.axhline(0, color=WONG["purple"], linestyle="--", lw=0.8,
                         label="Threshold On (2.0x Floor)")
line_thr_off = ax.axhline(0, color=WONG["orange"], linestyle=":", lw=0.8,
                          label="Threshold Off (1.5x Floor)")
line_floor = ax.axhline(0, color=WONG["black"], linestyle="-.", lw=0.6,
                        label="Noise Floor")
ax.set_xlabel("Hardware Time (s)")
ax.set_ylabel("RMS Amplitude (ADC Codes)")
ax.legend(loc="upper left")
figure.canvas.manager.set_window_title("STWIN.box S06 - RMS Monitor")


def on_key(event):
    global figure_count
    if event.key == "e":
        figure_count += 1
        base = DATA_DIR / f"s06_figure_{stamp}_{figure_count:02d}"
        figure.savefig(f"{base}.pdf")
        figure.savefig(f"{base}.png")
        print(f"[PLOT]  Figure export --> {base}.pdf / .png")


figure.canvas.mpl_connect("key_press_event", on_key)


def update(frame):
    global report_count, rx_buffer
    updated = False

    waiting = ser.in_waiting
    if waiting > 0:
        rx_buffer += ser.read(waiting).decode("utf-8", errors="ignore")
        if len(rx_buffer) > 32768:
            rx_buffer = rx_buffer[-8192:]
            first_nl = rx_buffer.find("\n")
            if first_nl != -1:
                rx_buffer = rx_buffer[first_nl + 1:]

    if "\n" not in rx_buffer:
        return line_peak, line_energy, line_thr_on, line_thr_off, line_floor

    lines = rx_buffer.split("\n")
    rx_buffer = lines.pop()
    now = datetime.now().isoformat(timespec="milliseconds")

    for raw_line in lines:
        raw_line = raw_line.strip()
        if not raw_line:
            continue

        header_match = REGEX_HEADER.search(raw_line)
        if header_match:
            if (int(header_match.group(1)) != SAMPLE_RATE_HZ
                    or int(header_match.group(2)) != BLOCK_SAMPLES):
                print("[UART]  WARNING --> firmware FS/BLOCK differ from "
                      "the constants of this script")
            report_count = 0
            state.update(lost=0, late=0, clip=0, events=0)
            history_time.clear()
            history_peak.clear()
            history_energy.clear()
            print(f"[UART]  {raw_line}")
            print("[UART]  BOARD RESET --> clean plot\n")
            continue

        calib_match = REGEX_CALIB.search(raw_line)
        if calib_match:
            calib_params["floor"] = float(calib_match.group(1))
            calib_params["thr_on"] = float(calib_match.group(2))
            calib_params["thr_off"] = float(calib_match.group(3))
            line_floor.set_ydata([calib_params["floor"]] * 2)
            line_thr_on.set_ydata([calib_params["thr_on"]] * 2)
            line_thr_off.set_ydata([calib_params["thr_off"]] * 2)
            print(f"[UART]  {raw_line}\n")
            continue

        report_match = REGEX_REPORT.search(raw_line)
        if report_match:
            rms_peak = float(report_match.group(1))
            rms_energy = float(report_match.group(2))
            events, lost, late, clip, blk = map(int, report_match.groups()[2:])
            hw_time_sec = blk * BLOCK_TIME_SEC

            report_count += 1
            if report_count == 1 or report_count % CONSOLE_PRINT_EVERY == 0:
                print(f"[UART]{hw_time_sec:8.3f} s | {raw_line}")
            if lost > state["lost"] or late > state["late"] or clip > 0:
                print(f"[UART]  WARNING @ {hw_time_sec:.3f} s --> "
                      f"lost: {lost} | late: {late} | clip: {clip}")
            state.update(lost=lost, late=late, clip=clip, events=events)

            history_time.append(hw_time_sec)
            history_peak.append(rms_peak)
            history_energy.append(rms_energy)
            csv_writer.writerow([
                now, blk, f"{hw_time_sec:.5f}", rms_peak, rms_energy,
                events, lost, late, clip, calib_params["floor"],
                calib_params["thr_on"], calib_params["thr_off"],
            ])
            updated = True
            continue

        print(f"[UART]  {raw_line}")

    if updated and history_time:
        csv_file.flush()
        line_peak.set_data(history_time, history_peak)
        line_energy.set_data(history_time, history_energy)
        t_latest = history_time[-1]
        ax.set_xlim(max(0.0, t_latest - PLOT_WINDOW_SEC),
                    max(PLOT_WINDOW_SEC, t_latest))
        max_y = max(max(history_peak), calib_params["thr_on"] * 1.2, 10.0)
        ax.set_ylim(0, max_y * 1.15)
        figure.canvas.manager.set_window_title(
            f"STWIN.box S06 - RMS Monitor | {t_latest:.2f} s | "
            f"events {state['events']} | lost {state['lost']} | "
            f"late {state['late']} | clip {state['clip']}")

    return line_peak, line_energy, line_thr_on, line_thr_off, line_floor


anime = animation.FuncAnimation(figure, update, interval=20,
                                cache_frame_data=False)
try:
    plt.tight_layout()
    plt.show()
except KeyboardInterrupt:
    print("\nSHUTDOWN")
finally:
    csv_file.close()
    ser.close()
    print(f"DATASET location: {csv_path}")
