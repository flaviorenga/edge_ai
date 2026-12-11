# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import json
import struct
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import serial
import soundfile

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR.parents[1] / "models"))

from paths import BENCH_RAW_DIR

BAUD = 921600
FS_HZ = 25000
HOP = 256
SAMPLE_SCALE = 4.0          # 4 LSB = 1 ADC code

SYNC = struct.pack("<I", 0xC0DEFACE)
HEAD_FORMAT = "<IIII"       # sync, block, cycles, clips
HEAD_SIZE = struct.calcsize(HEAD_FORMAT)
PACKET_SIZE = HEAD_SIZE + 2 * HOP
CYCLE_BUDGET = 128000000 * 2048 // 200000

REPORT_PERIOD_SEC = 1.0
READ_TIMEOUT_SEC = 0.1
FLUSH_SEC = 0.5           # [s] read and drop after the port opens

PACKET_DTYPE = np.dtype([("id", "<u4"), ("t", "<f8"), ("cycles", "<u4"),
                         ("clips", "<u4")])

state = {
    "last": None, "lost": 0, "dup": 0, "reset": 0, "total": 0,
    "clips": 0, "cyc_max": 0, "count": 0, "bytes": 0, "sum": 0.0,
    "square": 0.0,
}


def port_find() -> str:

    ports = sorted(Path("/dev").glob("cu.usbmodem*"))
    if not ports:
        sys.exit("port | no /dev/cu.usbmodem*")
    return str(ports[0])


def packet_next(
    data: bytearray
) -> bytes:

    # NOTE: a packet counts only if the next SYNC sits right after it
    #       -> a SYNC pattern inside the samples cannot fool the reader
    while True:
        i = data.find(SYNC)
        if i < 0 or len(data) < i + PACKET_SIZE + len(SYNC):
            return b""
        if data[i + PACKET_SIZE:i + PACKET_SIZE + len(SYNC)] == SYNC:
            packet = bytes(data[i:i + PACKET_SIZE])
            del data[:i + PACKET_SIZE]
            return packet
        del data[:i + 1]


def packet_store(
    packet: bytes,
    wav: soundfile.SoundFile,
    index_file
) -> None:

    # NOTE: dup -> drop, reset of the board -> new count, gap -> zeros
    _, block, cycles, clips = struct.unpack_from(HEAD_FORMAT, packet)
    samples = np.frombuffer(packet, "<i2", HOP, HEAD_SIZE)
    last = state["last"]

    if last is not None and block == last:
        state["dup"] += 1
        print(f"dup   | block {block}", flush=True)
        return
    if last is not None and block < last:
        state["reset"] += 1
        print(f"reset | block {last} -> {block}", flush=True)
    elif last is not None and block > last + 1:
        gap = block - last - 1
        state["lost"] += gap
        print(f"lost  | block {last + 1} | {gap} blocks -> zeros", flush=True)
        wav.write(np.zeros(gap * HOP, dtype=np.int16))
    state["last"] = block

    wav.write(samples)
    index_file.write(np.array([(block, time.time(), cycles, clips)],
                              dtype=PACKET_DTYPE).tobytes())
    state["total"] += 1
    state["count"] += 1
    state["bytes"] += PACKET_SIZE
    state["clips"] += clips
    state["cyc_max"] = max(state["cyc_max"], cycles)
    codes = samples / SAMPLE_SCALE
    state["sum"] += float(np.sum(codes))
    state["square"] += float(np.sum(codes ** 2))


def main() -> None:

    # NOTE: python s12_recorder.py <label> [minutes, 0 = until Ctrl+C]
    label = sys.argv[1] if len(sys.argv) > 1 else "test"
    minutes = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
    port_name = port_find()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = BENCH_RAW_DIR / f"s12_{stamp}_{label}"
    session_dir.mkdir(parents=True)
    meta = {
        "device": "S12", "label": label, "start": stamp, "fs_hz": FS_HZ,
        "wav": "PCM_16 mono, 4 LSB = 1 ADC code, 0 = mid scale 8192",
        "packets": "<u4 id + <f8 t + <u4 cycles + <u4 clips",
    }

    port = serial.Serial(port_name, BAUD, timeout=READ_TIMEOUT_SEC)
    port.reset_input_buffer()
    # NOTE: the STLINK keeps the last packet of the previous session
    #       and sends it first -> read and drop the first FLUSH_SEC
    drop_bytes = 0
    flush_end = time.time() + FLUSH_SEC
    while time.time() < flush_end:
        drop_bytes += len(port.read(8192))
    print(f"flush | {FLUSH_SEC} s | {drop_bytes} B dropped", flush=True)
    print(f"port | {port_name} | {BAUD} Bd | Ctrl+C = exit", flush=True)
    print(f"data | {session_dir}", flush=True)

    data = bytearray()
    start = last = time.time()
    try:
        with soundfile.SoundFile(session_dir / "audio.wav", "w",
                                 samplerate=FS_HZ, channels=1,
                                 subtype="PCM_16") as wav, \
                open(session_dir / "packets.bin", "wb") as index_file:
            while minutes <= 0.0 or time.time() - start < 60.0 * minutes:
                data += port.read(8192)
                packet = packet_next(data)
                while packet:
                    packet_store(packet, wav, index_file)
                    packet = packet_next(data)

                now = time.time()
                if now - last >= REPORT_PERIOD_SEC and state["count"]:
                    span = now - last
                    # NOTE: rms around the mean -> the DC of the
                    #       microphone bias does not count as sound
                    size = state["count"] * HOP
                    mean = state["sum"] / size
                    rms = np.sqrt(max(state["square"] / size - mean ** 2, 0.0))
                    rate = state["count"] / span
                    print(f"{span:5.2f} s | {rate:5.1f} pkt/s"
                          f" | {state['bytes'] / span / 1000:5.1f} kB/s"
                          f" | lost {state['lost']} | dup {state['dup']}"
                          f" | cyc {100 * state['cyc_max'] // CYCLE_BUDGET} %"
                          f" | clip {state['clips']} | mean {mean:+6.1f}"
                          f" | rms {rms:5.2f} code"
                          f" | total {state['total']}", flush=True)
                    state["count"] = 0
                    state["bytes"] = 0
                    state["sum"] = 0.0
                    state["square"] = 0.0
                    state["cyc_max"] = 0
                    last = now
    except KeyboardInterrupt:
        pass
    port.close()

    # NOTE: meta.json -> totals of the session, read back the WAV length
    info = soundfile.info(session_dir / "audio.wav")
    meta.update({
        "seconds": round(info.duration, 2), "samples": info.frames,
        "total": state["total"], "lost": state["lost"], "dup": state["dup"],
        "reset": state["reset"], "clips": state["clips"],
    })
    (session_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    print(f"file | audio.wav | {info.duration:.1f} s | {info.frames} samples",
          flush=True)
    print(f"exit | total {state['total']} | lost {state['lost']}"
          f" | dup {state['dup']} | reset {state['reset']}"
          f" | clip {state['clips']}", flush=True)


if __name__ == "__main__":
    main()
