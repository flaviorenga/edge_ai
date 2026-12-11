# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import glob
import subprocess
import sys
import time
from pathlib import Path

import serial

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR.parents[1] / "models"))

from paths import S13_LOG_DIR

BAUD = 921600               # [Bd] USART2 of the board
RUN_SEC = 20.0              # [s] default length of the read
TAGS = ("S13", "TEST", "AE", "CYC")
RESET_CMD = ["STM32_Programmer_CLI", "-c", "port=SWD", "-rst"]
STAGES = ("conv", "fir", "frame", "fft", "mel", "push")


def board_reset() -> bool:

    # NOTE: software reset over SWD -> no hand on the board
    result = subprocess.run(RESET_CMD, capture_output=True, text=True)
    return "Software reset is performed" in result.stdout


def main() -> None:

    # NOTE: python s13_monitor.py [seconds]
    run_sec = float(sys.argv[1]) if len(sys.argv) > 1 else RUN_SEC
    S13_LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = S13_LOG_DIR / time.strftime("mon_%Y%m%d_%H%M%S.txt")
    port = serial.Serial(glob.glob("/dev/cu.usbmodem*")[0], BAUD,
                         timeout=1)
    port.reset_input_buffer()
    print(f"reset | {'ok' if board_reset() else 'FAIL'}"
          f" | log {log_path.name}", flush=True)

    # NOTE: the STLINK may still hold lines of the old firmware
    #       -> skip every line until the boot line "S13 |" of this reset
    lines = []
    boot = False
    end = time.time() + run_sec
    with open(log_path, "w") as log:
        while time.time() < end:
            line = port.readline().decode(errors="replace").strip()
            boot = boot or line.startswith("S13 |")
            if boot and line.startswith(TAGS):
                stamp = time.strftime("%H:%M:%S")
                print(f"{stamp} {line}", flush=True)
                log.write(f"{stamp} {line}\n")
                lines.append(line)

    # NOTE: live AE line -> fields 3 score, 7 load, 8 lost, 10 alarm
    rows = [[f.strip() for f in line.split("|")] for line in lines
            if line.startswith("AE") and "load" in line]
    if rows:
        score = [float(r[3].split()[1]) for r in rows]
        load = [int(r[7].split()[1]) for r in rows]
        lost = int(rows[-1][8].split()[1])
        alarm = sum(int(r[10].split()[1]) for r in rows if len(r) > 10)
        print(f"sum   | lines {len(rows)} | score {min(score):.4f} .."
              f" {max(score):.4f} | load max {max(load)} %"
              f" | lost {lost} | alarm {alarm}", flush=True)

    # NOTE: CYC line -> fields 2..7 = largest cycles of each stage
    rows = [[f.strip() for f in line.split("|")] for line in lines
            if line.startswith("CYC")]
    if rows:
        peak = [max(int(r[2 + k].split()[1]) for r in rows)
                for k in range(len(STAGES))]
        text = " | ".join(f"{name} {value}"
                          for name, value in zip(STAGES, peak))
        print(f"cyc   | {text}", flush=True)


if __name__ == "__main__":
    main()
