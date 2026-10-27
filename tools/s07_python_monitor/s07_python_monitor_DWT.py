import sys
import re
import csv
from pathlib import Path
from datetime import datetime
from collections import deque
import serial
import serial.tools.list_ports
import matplotlib as mpl
import matplotlib.pyplot as plt
import matplotlib.animation as animation

BAUD_RATE = 921600
PLOT_WINDOW_SEC = 20.0
MAX_POINTS = 2000
CONSOLE_PRINT_EVERY = 25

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
    r"FS (\d+) Hz \| BLOCK (\d+) \| FRAME (\d+) \| BINS (\d+) (\d+) (\d+)"
    r" \| CLOCK (\d+) Hz \| FFT INIT (\d+)"
)
REGEX_FRAME = re.compile(
    r"blk (\d+) \| time (\d+\.\d+) \| low (\d+\.\d+) \| mid (\d+\.\d+)"
    r" \| ultra (\d+\.\d+) \| lost (\d+) \| late (\d+) \| clip (\d+)"
    r" \| cyc (\d+)"
)

config = {"fs_hz": 200000, "block_size": 2048, "clock_hz": 128000000}
state = {"count_lost": 0, "count_late": 0, "frame_count": 0}
history_time = deque(maxlen=MAX_POINTS)
history_rms = {name: deque(maxlen=MAX_POINTS)
               for name in ("rms_time", "rms_low", "rms_mid", "rms_ultra")}
history_load = deque(maxlen=MAX_POINTS)
rx_buffer = ""
figure_count = 0

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
csv_path = DATA_DIR / f"s07_frames_{stamp}.csv"
csv_file = open(csv_path, mode="w", newline="")
csv_writer = csv.writer(csv_file)
csv_writer.writerow([
    "timestamp", "block_size", "blocks_done", "hw_time_sec", "rms_time",
    "rms_low", "rms_mid", "rms_ultra", "count_lost", "count_late",
    "frame_clip_count", "cycle_max", "load_rate",
])

print("\n" + "=" * 70)
print(f" SERIAL PORT   : {SERIAL_PORT} @ {BAUD_RATE} baud")
print(f" OUTPUT CSV    : {csv_path}")
print(" START         : press RESET on the board now")
print(" KEYS          : 'e' export figure (PDF + PNG)")
print("=" * 70 + "\n")

ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=0, exclusive=True)
ser.reset_input_buffer()

figure, (ax_r, ax_c) = plt.subplots(2, 1, figsize=(FIG_WIDTH_IN, 4.5))
lines_rms = {}
for name, label, color in (("rms_time", "Total (Time Domain)", "black"),
                           ("rms_low", "Low (0.1-3.9 kHz)", "blue"),
                           ("rms_mid", "Mid (4.0-19.9 kHz)", "green"),
                           ("rms_ultra", "Ultra (20.0-80.0 kHz)",
                            "vermillion")):
    lines_rms[name], = ax_r.plot([], [], drawstyle="steps-pre",
                                 color=WONG[color], label=label)
ax_r.set_yscale("log")
ax_r.set_xlabel("Hardware Time (s)")
ax_r.set_ylabel("RMS (ADC Codes)")
ax_r.legend(loc="upper right", ncol=4)
line_load, = ax_c.plot([], [], drawstyle="steps-pre", color=WONG["blue"],
                       label="Slowest Block of the Frame")
ax_c.axhline(100, color=WONG["vermillion"], linestyle=":", lw=0.5,
             label="Block Time")
ax_c.set_ylim(0, 120)
ax_c.set_xlabel("Hardware Time (s)")
ax_c.set_ylabel("Compute Time (% of Block)")
ax_c.legend(loc="lower right")
for ax_panel, panel_label in ((ax_r, "a"), (ax_c, "b")):
    ax_panel.text(-0.07, 1.02, panel_label, transform=ax_panel.transAxes,
                  fontsize=8, fontweight="bold", va="bottom")
figure.canvas.manager.set_window_title("STWIN.box S07 - Integrity Monitor")


def on_key(event):
    global figure_count
    if event.key == "e":
        figure_count += 1
        base = DATA_DIR / f"s07_figure_{stamp}_{figure_count:02d}"
        figure.savefig(f"{base}.pdf")
        figure.savefig(f"{base}.png")
        print(f"[PLOT]  Figure export --> {base}.pdf / .png")


figure.canvas.mpl_connect("key_press_event", on_key)


def read_header(match):
    config["fs_hz"] = int(match.group(1))
    config["block_size"] = int(match.group(2))
    config["clock_hz"] = int(match.group(7))
    state.update(count_lost=0, count_late=0, frame_count=0)
    history_time.clear()
    history_load.clear()
    for values in history_rms.values():
        values.clear()


def read_frame(match, now):
    blocks_done = int(match.group(1))
    rms = dict(zip(history_rms, map(float, match.groups()[1:5])))
    count_lost, count_late, frame_clip_count, cycle_max = map(
        int, match.groups()[5:9])
    hw_time_sec = blocks_done * config["block_size"] / config["fs_hz"]
    block_cycles = (config["clock_hz"] * config["block_size"]
                    / config["fs_hz"])
    load_rate = 100.0 * cycle_max / block_cycles

    if (count_lost > state["count_lost"] or count_late > state["count_late"]
            or frame_clip_count > 0):
        print(f"[UART]  WARNING @ {hw_time_sec:.3f} s --> lost: "
              f"{count_lost} | late: {count_late} | "
              f"clip: {frame_clip_count}")
    state.update(count_lost=count_lost, count_late=count_late)
    state["frame_count"] += 1

    history_time.append(hw_time_sec)
    for name, value in rms.items():
        history_rms[name].append(max(value, 0.01))
    history_load.append(load_rate)
    csv_writer.writerow([
        now, config["block_size"], blocks_done, f"{hw_time_sec:.5f}",
        rms["rms_time"], rms["rms_low"], rms["rms_mid"], rms["rms_ultra"],
        count_lost, count_late, frame_clip_count, cycle_max,
        f"{load_rate:.2f}",
    ])


def update(frame):
    global rx_buffer
    updated = False

    waiting = ser.in_waiting
    if waiting > 0:
        rx_buffer += ser.read(waiting).decode("utf-8", errors="ignore")
    if "\n" not in rx_buffer:
        return (line_load, *lines_rms.values())

    lines = rx_buffer.split("\n")
    rx_buffer = lines.pop()
    now = datetime.now().isoformat(timespec="milliseconds")

    for raw_line in lines:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        header_match = REGEX_HEADER.search(raw_line)
        if header_match:
            read_header(header_match)
            print(f"[UART]  {raw_line}")
            print("[UART]  BOARD RESET --> clean plot\n")
            continue
        frame_match = REGEX_FRAME.search(raw_line)
        if frame_match:
            read_frame(frame_match, now)
            if (state["frame_count"] == 1
                    or state["frame_count"] % CONSOLE_PRINT_EVERY == 0):
                print(f"[UART]  {raw_line}")
            updated = True
            continue
        print(f"[UART]  {raw_line}")

    if updated and history_time:
        csv_file.flush()
        for name, line in lines_rms.items():
            line.set_data(history_time, history_rms[name])
        line_load.set_data(history_time, history_load)
        t_latest = history_time[-1]
        for ax_panel in (ax_r, ax_c):
            ax_panel.set_xlim(max(0.0, t_latest - PLOT_WINDOW_SEC),
                              max(PLOT_WINDOW_SEC, t_latest))
        top = max(max(values) for values in history_rms.values())
        ax_r.set_ylim(0.5, max(top * 2.0, 50.0))
        figure.canvas.manager.set_window_title(
            f"STWIN.box S07 - Integrity Monitor | {t_latest:.2f} s | "
            f"lost {state['count_lost']} | late {state['count_late']} | "
            f"load {history_load[-1]:.1f} %")

    return (line_load, *lines_rms.values())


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
