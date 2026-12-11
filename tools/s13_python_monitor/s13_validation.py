# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import glob
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
import serial

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR.parents[1] / "models"))

from paths import BENCH_AE_DIR

BAUD = 921600               # [Bd] USART2 of the board
CLOCK_HZ = 128e6            # [Hz] core clock of the board
SIZE = 320                  # network input and output, float32
SYNC_WORD = 0xC0DE5A1D
PACKET = 16 + 4 * SIZE      # sync, index, cycles, status + output [B]
BOOT_SEC = 5.0              # [s] wait for the line "VAL | ready"
RESET_CMD = ["STM32_Programmer_CLI", "-c", "port=SWD", "-rst"]

# NOTE: model on the board (s13-v5) -> bench FC-AE and its windows
MODEL_PATH = BENCH_AE_DIR / "bench_ae_int8.onnx"
VAL_PATH = BENCH_AE_DIR / "bench_ae_val.npz"


def board_reset() -> bool:

    # NOTE: software reset over SWD -> no hand on the board
    result = subprocess.run(RESET_CMD, capture_output=True, text=True)
    return "Software reset is performed" in result.stdout


def board_ready(
    port: serial.Serial
) -> bool:

    # NOTE: boot text of s13 -> print it, stop at "VAL   | ready"
    end = time.time() + BOOT_SEC
    while time.time() < end:
        line = port.readline().decode(errors="replace").strip()
        if line.startswith(("S13", "TEST", "VAL")):
            print(line, flush=True)
        if line.startswith("VAL") and "ready" in line:
            return True
    return False


def board_run(
    port: serial.Serial,
    rows: np.ndarray
) -> tuple:

    # NOTE: one window out, one packet back, then the next window
    outs = np.zeros_like(rows)
    cycles = np.zeros(len(rows), dtype=np.int64)
    for i, row in enumerate(rows):
        port.write(row.astype("<f4").tobytes())
        data = port.read(PACKET)
        if len(data) != PACKET:
            raise RuntimeError(f"window {i}: {len(data)} of {PACKET} B")
        head = np.frombuffer(data[:16], dtype="<u4")
        if head[0] != SYNC_WORD or head[1] != i or head[3] != 0:
            raise RuntimeError(f"window {i}: sync {head[0]:#x}"
                               f" index {head[1]} status {head[3]:#x}")
        cycles[i] = head[2]
        outs[i] = np.frombuffer(data[16:], dtype="<f4")
    return outs, cycles


def main() -> None:

    # NOTE: python s13_validation.py, with AE_VAL 1 on the board
    rows = np.load(VAL_PATH)["m_inputs_1"]
    rows = rows.reshape(len(rows), SIZE).astype(np.float32)
    session = ort.InferenceSession(str(MODEL_PATH))
    refs = np.concatenate([session.run(None, {"input": row[None, :]})[0]
                           for row in rows]).astype(np.float32)
    print(f"onnx  | {MODEL_PATH.name} | windows {len(rows)} | size {SIZE}",
          flush=True)

    port = serial.Serial(glob.glob("/dev/cu.usbmodem*")[0], BAUD,
                         timeout=2)
    port.reset_input_buffer()
    print(f"reset | {'ok' if board_reset() else 'FAIL'}", flush=True)
    if not board_ready(port):
        print("val   | no line VAL ready -> is AE_VAL 1 ?", flush=True)
        return

    start = time.time()
    outs, cycles = board_run(port, rows)
    print(f"link  | {len(rows)} windows in {time.time() - start:.1f} s",
          flush=True)

    # NOTE: same numbers as stedgeai validate -> board vs int8 ONNX
    diff = outs.astype(np.float64) - refs
    rmse = np.sqrt(np.mean(diff ** 2))
    l2r = np.linalg.norm(diff) / np.linalg.norm(refs)
    cos = (np.sum(outs.astype(np.float64) * refs)
           / (np.linalg.norm(outs.astype(np.float64))
              * np.linalg.norm(refs.astype(np.float64))))
    same = int(np.sum(np.all(outs == refs, axis=1)))
    print(f"diff  | rmse {rmse:.3e} | max {np.abs(diff).max():.3e}"
          f" | l2r {l2r:.3e} | cos {cos:.6f}", flush=True)
    print(f"same  | {same} of {len(rows)} windows bit for bit", flush=True)

    # NOTE: window score (mean square error) board vs Mac
    board = np.mean((outs.astype(np.float64) - rows) ** 2, axis=1)
    mac = np.mean((refs.astype(np.float64) - rows) ** 2, axis=1)
    print(f"score | max rel diff {np.max(np.abs(board / mac - 1.0)):.3e}",
          flush=True)
    print(f"time  | cycles {cycles.min()} .. {cycles.max()}"
          f" | {1e3 * cycles.mean() / CLOCK_HZ:.3f} ms", flush=True)


if __name__ == "__main__":
    main()
