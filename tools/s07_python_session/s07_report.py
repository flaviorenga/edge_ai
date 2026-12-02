import sys
import csv
import glob
from pathlib import Path
import numpy as np

CLOCK_HZ = 128000000
FLOOR_START_SEC = 2.0
SETTLE_SHOW_FRAMES = 12

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR.parent / "s07_python_monitor" / "data"

test_name = sys.argv[1] if len(sys.argv) > 1 else "T?"
if len(sys.argv) > 2:
    csv_path = sys.argv[2]
else:
    csv_path = sorted(glob.glob(str(DATA_DIR / "s07_frames_*.csv")))[-1]

with open(csv_path) as csv_file:
    rows = list(csv.DictReader(csv_file))

start = 0
for row_index in range(1, len(rows)):
    if (float(rows[row_index]["hw_time_sec"])
            < float(rows[row_index - 1]["hw_time_sec"])):
        start = row_index
rows = rows[start:]


def read_column(name):
    return np.array([float(r[name]) for r in rows])


hw_time_sec = read_column("hw_time_sec")
rms_time = read_column("rms_time")
cycle_max = read_column("cycle_max")
load_rate = read_column("load_rate")
block_size = int(rows[0]["block_size"])

floor_mask = hw_time_sec >= FLOOR_START_SEC
if not floor_mask.any():
    floor_mask = hw_time_sec >= hw_time_sec[len(hw_time_sec) // 2]
floor_median = np.median(rms_time[floor_mask])
floor_p90 = np.percentile(rms_time[floor_mask], 90)
settled = np.nonzero(rms_time <= floor_p90)[0]
settle_ms = hw_time_sec[settled[0]] * 1000.0 if settled.size else np.nan

duration = hw_time_sec[-1] - hw_time_sec[0]
count_lost = int(read_column("count_lost")[-1])
count_late = int(read_column("count_late")[-1])
clip_frames = int((read_column("frame_clip_count") > 0).sum())

print(f"\nFILE          : {csv_path}")
print(f"TEST          : {test_name} (BLOCK {block_size})")
print("\n1. INTEGRITY")
print(f"   DURATION   : {duration:.1f} s ({len(rows)} frames, "
      f"first at {hw_time_sec[0] * 1000:.0f} ms)")
print(f"   LOST/LATE  : {count_lost} / {count_late}")
print(f"   CLIP       : {clip_frames} frames")

print("\n2. SETTLE AFTER POWER-ON")
print(f"   FLOOR      : median {floor_median:.2f}, "
      f"P90 {floor_p90:.2f} (frames after {FLOOR_START_SEC} s)")
print(f"   SETTLE     : {settle_ms:.0f} ms (first frame at or under P90)")
for t, value in zip(hw_time_sec[:SETTLE_SHOW_FRAMES],
                    rms_time[:SETTLE_SHOW_FRAMES]):
    excess_db = 20.0 * np.log10(value / floor_median)
    print(f"   {t * 1000:6.0f} ms  TIME {value:8.2f}  {excess_db:+6.1f} dB")

print("\n3. NOISE FLOOR PER BAND (median [P10, P90])")
for name in ("rms_time", "rms_low", "rms_mid", "rms_ultra"):
    values = read_column(name)[floor_mask]
    print(f"   {name.upper():10} : {np.median(values):7.2f} "
          f"[{np.percentile(values, 10):.2f}, "
          f"{np.percentile(values, 90):.2f}]")

print("\n4. COMPUTE COST PER BLOCK (slowest block of each frame)")
print(f"   CYCLES     : median {np.median(cycle_max):.0f}, "
      f"max {cycle_max.max():.0f}")
print(f"   TIME       : median {np.median(cycle_max) / CLOCK_HZ * 1e6:.0f} us"
      f", max {cycle_max.max() / CLOCK_HZ * 1e6:.0f} us")
print(f"   LOAD       : median {np.median(load_rate):.1f} %, "
      f"max {load_rate.max():.1f} % of the block time")

print("\nLaTeX row:")
print(f"{test_name} & {block_size} & {duration:.1f} & {len(rows)}"
      f" & {count_lost} & {count_late} & {clip_frames}"
      f" & {settle_ms:.0f} & {floor_median:.2f}"
      f" & {np.median(read_column('rms_low')[floor_mask]):.2f}"
      f" & {np.median(read_column('rms_mid')[floor_mask]):.2f}"
      f" & {np.median(read_column('rms_ultra')[floor_mask]):.2f}"
      f" & {np.median(cycle_max):.0f} & {load_rate.max():.1f} \\\\")
