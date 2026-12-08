# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import sys
from pathlib import Path

import numpy as np

SETTLE_SEC = 30.0           # [s] skip after each phase change (spin up)
NOTE_MARGIN_SEC = 5.0       # [s] extra time on each side of a noise note
PHASES = ("off", "normal", "intake", "medium", "tape")


def clock(
    stamp: str
) -> float:

    # NOTE: "HH:MM:SS" -> seconds of the day
    hour, minute, second = stamp.split(":")
    return 3600.0 * int(hour) + 60.0 * int(minute) + float(second)


def log_read(
    path: Path
) -> tuple:

    # NOTE: "HH:MM:SS AE | n | ... | alarm a | alarms b" -> time, alarm,
    #       score; the line closes ~1 s of audio -> time - 1 s = start
    times, alarms, scores = [], [], []
    for line in path.read_text().splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].startswith("AE") \
                or "alarm" not in parts[1]:
            continue
        fields = [f.strip() for f in parts[1].split("|")]
        times.append(clock(parts[0]) - 1.0)
        scores.append(float(fields[3].split()[1]))
        alarms.append(int(fields[10].split()[1]))
    return np.array(times), np.array(alarms), np.array(scores)


def note_read(
    path: Path
) -> tuple:

    # NOTE: "HH:MM:SS phase" -> phase change
    #       "HH:MM:SS HH:MM:SS text" -> noise span
    changes, spans = [], []
    for line in path.read_text().splitlines():
        parts = line.split(maxsplit=2)
        if len(parts) >= 2 and parts[1] in PHASES:
            changes.append((clock(parts[0]), parts[1]))
        elif len(parts) >= 2 and parts[1].count(":") == 2:
            spans.append((clock(parts[0]), clock(parts[1])))
    return sorted(changes), spans


def main() -> None:

    # NOTE: python s13_live.py <mon log> <note file>
    times, alarms, scores = log_read(Path(sys.argv[1]))
    changes, spans = note_read(Path(sys.argv[2]))
    phase = np.full(len(times), "", dtype=object)
    settle = np.zeros(len(times), dtype=bool)
    for (start, name), nxt in zip(changes, changes[1:] + [(1e9, "")]):
        inside = (times >= start) & (times < nxt[0])
        phase[inside] = name
        settle |= inside & (times < start + SETTLE_SEC)
    noisy = np.zeros(len(times), dtype=bool)
    for first, last in spans:
        noisy |= ((times + 1.0 > first - NOTE_MARGIN_SEC)
                  & (times < last + NOTE_MARGIN_SEC))
    print(f"log   | seconds {len(times)} | alarms {alarms.sum()}"
          f" | phases {len(changes)} | noise notes {len(spans)}", flush=True)
    for name in PHASES:
        base = (phase == name) & ~settle
        clean = base & ~noisy
        if not base.any():
            continue
        rate = 100.0 * alarms[base].mean()
        rate_clean = 100.0 * alarms[clean].mean() if clean.any() else 0.0
        extra = ""
        if name == "normal":
            extra = (f" | alarm/h {36.0 * rate:6.1f}"
                     f" | clean {36.0 * rate_clean:6.1f}")
        print(f"phase | {name:6s} | seconds {base.sum():4d}"
              f" | alarm {rate:5.1f} % | clean {clean.sum():4d} s"
              f" {rate_clean:5.1f} % | score median"
              f" {np.median(scores[base]):6.3f}{extra}", flush=True)


if __name__ == "__main__":
    main()
