# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import argparse
import json
import queue
import re
import struct
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import serial
import soundfile

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR.parents[1] / "models"))

from paths import RAW_DIR, ROOT_DIR

BAUD = 921600               # [Bd] USART2 of the board
FS_HZ = 25000               # [Hz] sample rate after FIR and decimation
HOP = 256                   # samples per packet (one block of 10.24 ms)
SAMPLE_SCALE = 4.0          # 4 LSB = 1 ADC code
PACKET_RATE = FS_HZ / HOP   # [1/s] packets per second, 97.66

SYNC = struct.pack("<I", 0xC0DEFACE)
HEAD_FORMAT = "<IIII"       # sync, block, cycles, clips
HEAD_SIZE = struct.calcsize(HEAD_FORMAT)
PACKET_SIZE = HEAD_SIZE + 2 * HOP
CYCLE_BUDGET = 128000000 * 2048 // 200000

REPORT_PERIOD_SEC = 1.0     # [s] one status line
READ_TIMEOUT_SEC = 0.1      # [s] timeout of one serial read
FLUSH_SEC = 0.5             # [s] read and drop after the port opens
CHECK_SEC = 3.0             # [s] check of the board before the record
RATE_MIN = 90.0             # [1/s] below -> warn, packets missing

NAME_RULE = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
SESSION_RULE = re.compile(r"s12_\d{8}_\d{6}_(.+)")

PACKET_DTYPE = np.dtype([("id", "<u4"), ("t", "<f8"), ("cycles", "<u4"),
                         ("clips", "<u4")])

state = {
    "last": None, "lost": 0, "dup": 0, "reset": 0, "total": 0,
    "clips": 0, "cyc_max": 0, "count": 0, "bytes": 0, "sum": 0.0,
    "square": 0.0, "frames": 0,
}


def ports_list() -> list:

    return sorted(str(p) for p in Path("/dev").glob("cu.usbmodem*"))


def name_check(
    text: str
) -> bool:

    # NOTE: lower case letters, digits, _ and - only -> safe folder names
    return NAME_RULE.fullmatch(text) is not None


def datasets_list(
    root: Path
) -> list:

    # NOTE: a dataset = a folder of root with at least one s12 session
    if not root.is_dir():
        return []
    return sorted(d.name for d in root.iterdir()
                  if d.is_dir() and any(d.glob("s12_*")))


def labels_list(
    dataset_dir: Path
) -> list:

    labels = set()
    if dataset_dir.is_dir():
        for d in dataset_dir.glob("s12_*"):
            match = SESSION_RULE.fullmatch(d.name)
            if match:
                labels.add(match.group(1))
    return sorted(labels)


def answer_get(
    question: str,
    default: str
) -> str:

    text = input(f"ask   | {question} [{default}]: ").strip()
    return text if text else default


def name_ask(
    question: str,
    choices: list
) -> str:

    # NOTE: a number picks one of the choices, a new name adds one
    for k, name in enumerate(choices, 1):
        print(f"      | {k}. {name}", flush=True)
    while True:
        text = input(f"ask   | {question} (number or new name): ").strip()
        if text.isdigit() and 1 <= int(text) <= len(choices):
            return choices[int(text) - 1]
        if text.isdigit() and not choices:
            print("error | empty list: type a new name", flush=True)
            continue
        if text.isdigit():
            print(f"error | number out of the list 1..{len(choices)}",
                  flush=True)
            continue
        if name_check(text):
            return text
        print("error | use a-z, 0-9, _ and - (max 40), e.g. pump_a",
              flush=True)


def gaps_ask(
    args: argparse.Namespace,
    root: Path
) -> None:

    # NOTE: guided mode -> ask only what the command line did not give
    ports = ports_list()
    if args.port is None and len(ports) > 1:
        args.port = name_ask_port(ports)
    if args.dataset is None:
        print(f"data  | root {root}", flush=True)
        args.dataset = name_ask("dataset", datasets_list(root))
    if args.label is None:
        args.label = name_ask("label", labels_list(root / args.dataset))
    while args.minutes is None:
        text = answer_get("minutes, 0 = until Ctrl+C", "0")
        try:
            args.minutes = max(float(text.replace(",", ".")), 0.0)
        except ValueError:
            print("error | minutes as a number, e.g. 10 or 0,5", flush=True)
    if args.note is None:
        args.note = answer_get("note for meta.json", "")


def name_ask_port(
    ports: list
) -> str:

    for k, name in enumerate(ports, 1):
        print(f"      | {k}. {name}", flush=True)
    while True:
        text = input("ask   | port (number): ").strip()
        if text.isdigit() and 1 <= int(text) <= len(ports):
            return ports[int(text) - 1]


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


def board_check(
    port: serial.Serial
) -> dict:

    # NOTE: CHECK_SEC of packets, nothing on disk -> rate, level, clips
    data = bytearray()
    count = 0
    clips = 0
    square = 0.0
    total = 0.0
    size = 0
    end = time.time() + CHECK_SEC
    while time.time() < end:
        data += port.read(8192)
        packet = packet_next(data)
        while packet:
            _, _, _, clip = struct.unpack_from(HEAD_FORMAT, packet)
            codes = np.frombuffer(packet, "<i2", HOP, HEAD_SIZE)
            codes = codes / SAMPLE_SCALE
            count += 1
            clips += clip
            total += float(np.sum(codes))
            square += float(np.sum(codes ** 2))
            size += HOP
            packet = packet_next(data)
    rms = 0.0
    if size:
        mean = total / size
        rms = float(np.sqrt(max(square / size - mean ** 2, 0.0)))
    return {"rate": count / CHECK_SEC, "clips": clips, "rms": rms}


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
        state["frames"] += gap * HOP
    state["last"] = block

    wav.write(samples)
    state["frames"] += HOP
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


def report_print(
    span: float
) -> None:

    # NOTE: rms around the mean -> the DC of the microphone bias
    #       does not count as sound
    size = state["count"] * HOP
    mean = state["sum"] / size
    rms = np.sqrt(max(state["square"] / size - mean ** 2, 0.0))
    print(f"{span:5.2f} s | {state['count'] / span:5.1f} pkt/s"
          f" | {state['bytes'] / span / 1000:5.1f} kB/s"
          f" | lost {state['lost']} | dup {state['dup']}"
          f" | cyc {100 * state['cyc_max'] // CYCLE_BUDGET} %"
          f" | clip {state['clips']} | mean {mean:+6.1f}"
          f" | rms {rms:5.2f} code"
          f" | time {state['frames'] / FS_HZ:7.1f} s", flush=True)
    state["count"] = 0
    state["bytes"] = 0
    state["sum"] = 0.0
    state["square"] = 0.0
    state["cyc_max"] = 0


def mark_listen(
    marks: queue.Queue,
    pause: threading.Event
) -> None:

    # NOTE: Enter -> start of the mark, status lines on hold, then the
    #       text + Enter -> end of the mark (Enter alone = "mark"); the
    #       span covers the keys too; text + Enter in one go -> one
    #       mark of zero length; the record never stops
    while True:
        try:
            text = input().strip()
            frames = state["frames"]
            frames_end = frames
            if not text:
                pause.set()
                sec = int(frames / FS_HZ)
                print(f"mark  | {sec // 60:02d}:{sec % 60:02d}"
                      " | text + Enter (Enter = mark): ", end="",
                      flush=True)
                text = input().strip() or "mark"
                frames_end = state["frames"]
        except (EOFError, OSError):
            pause.clear()
            return
        pause.clear()
        marks.put((frames, frames_end, text))


def mark_write(
    frames: int,
    frames_end: int,
    text: str,
    note_file
) -> None:

    # NOTE: times of the mark = positions in the WAV -> same clock as
    #       audio; line "mm:ss mm:ss text" as in the note.txt of the bench
    sec = int(frames / FS_HZ)
    sec_end = int(frames_end / FS_HZ + 0.999)
    stamp = f"{sec // 60:02d}:{sec % 60:02d}"
    stamp_end = f"{sec_end // 60:02d}:{sec_end % 60:02d}"
    note_file.write(f"{stamp} {stamp_end} {text}\n")
    note_file.flush()
    print(f"mark  | {stamp} {stamp_end} | {text}", flush=True)


def git_commit() -> str:

    try:
        result = subprocess.run(["git", "-C", str(ROOT_DIR), "rev-parse",
                                 "--short", "HEAD"],
                                capture_output=True, text=True, timeout=5)
        return result.stdout.strip() or "?"
    except (OSError, subprocess.SubprocessError):
        return "?"


def meta_write(
    session_dir: Path,
    meta: dict
) -> None:

    (session_dir / "meta.json").write_text(json.dumps(meta, indent=2))


def args_read() -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        description="S12 recorder: WAV at 25 kHz from the STWIN.box. "
                    "Without options it asks each field.")
    parser.add_argument("--dataset", help="folder of the dataset, "
                        "e.g. pump_a")
    parser.add_argument("--label", help="class of the session, "
                        "e.g. normal")
    parser.add_argument("--minutes", type=float,
                        help="length, 0 = until Ctrl+C")
    parser.add_argument("--note", help="free text for meta.json")
    parser.add_argument("--out", help="root folder of the datasets, "
                        f"default {RAW_DIR}")
    parser.add_argument("--port", help="serial port, "
                        "default the only /dev/cu.usbmodem*")
    return parser.parse_args()


def main() -> None:

    # NOTE: python s12_recorder.py                       -> guided mode
    #       python s12_recorder.py --dataset pump_a --label normal
    #                              --minutes 10 --note "valve open"
    args = args_read()
    root = Path(args.out).expanduser().resolve() if args.out else RAW_DIR
    guide = None in (args.dataset, args.label)
    for name in (args.dataset, args.label):
        if name is not None and not name_check(name):
            sys.exit(f"error | name {name!r}: use a-z, 0-9, _ and -")
    if guide:
        gaps_ask(args, root)
    args.minutes = 0.0 if args.minutes is None else args.minutes
    args.note = "" if args.note is None else args.note

    ports = ports_list()
    if args.port is None and not ports:
        sys.exit("port  | no /dev/cu.usbmodem*: check the USB cable")
    if args.port is None and len(ports) > 1:
        sys.exit("port  | more than one board: add --port, e.g. "
                 f"--port {ports[0]}")
    port_name = args.port or ports[0]

    port = serial.Serial(port_name, BAUD, timeout=READ_TIMEOUT_SEC)
    port.reset_input_buffer()
    # NOTE: the STLINK keeps the last packet of the previous session
    #       and sends it first -> read and drop the first FLUSH_SEC
    flush_end = time.time() + FLUSH_SEC
    while time.time() < flush_end:
        port.read(8192)

    check = board_check(port)
    print(f"check | {port_name} | {check['rate']:5.1f} pkt/s"
          f" | rms {check['rms']:5.2f} code | clip {check['clips']}",
          flush=True)
    if check["rate"] == 0.0:
        port.close()
        sys.exit("check | no S12 packets: flash the board with "
                 "bash s12_flash.sh, then run again")
    if check["rate"] < RATE_MIN:
        print(f"warn  | rate below {RATE_MIN:.0f} pkt/s: packets missing",
              flush=True)
    if check["clips"]:
        print("warn  | clips: the sound saturates the ADC", flush=True)

    dataset_dir = root / args.dataset
    print(f"plan  | dataset {args.dataset} | label {args.label}"
          f" | minutes {args.minutes:g} (0 = until Ctrl+C)", flush=True)
    print(f"plan  | folder {dataset_dir}", flush=True)
    if guide:
        text = input("ask   | Enter = start, q = exit: ").strip().lower()
        if text == "q":
            port.close()
            sys.exit("exit  | nothing on disk")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = dataset_dir / f"s12_{stamp}_{args.label}"
    session_dir.mkdir(parents=True)
    meta = {
        "device": "S12", "dataset": args.dataset, "label": args.label,
        "note": args.note, "start": stamp, "fs_hz": FS_HZ,
        "minutes": args.minutes, "port": port_name, "git": git_commit(),
        "check": check, "status": "record",
        "wav": "PCM_16 mono, 4 LSB = 1 ADC code, 0 = mid scale 8192",
        "packets": "<u4 id + <f8 t + <u4 cycles + <u4 clips",
        "note_txt": "mm:ss mm:ss text: start and end of each mark",
    }
    meta_write(session_dir, meta)

    marks = queue.Queue()
    pause = threading.Event()
    threading.Thread(target=mark_listen, args=(marks, pause),
                     daemon=True).start()
    print(f"data  | {session_dir}", flush=True)
    print("rec   | Enter = mark, then its text + Enter"
          " | Ctrl+C = stop", flush=True)

    status = "done"
    data = bytearray()
    port.reset_input_buffer()
    start = last = time.time()
    with soundfile.SoundFile(session_dir / "audio.wav", "w",
                             samplerate=FS_HZ, channels=1,
                             subtype="PCM_16") as wav, \
            open(session_dir / "packets.bin", "wb") as index_file, \
            open(session_dir / "note.txt", "a") as note_file:
        try:
            while (args.minutes <= 0.0
                   or time.time() - start < 60.0 * args.minutes):
                data += port.read(8192)
                packet = packet_next(data)
                while packet:
                    packet_store(packet, wav, index_file)
                    packet = packet_next(data)
                while not marks.empty():
                    frames, frames_end, text = marks.get()
                    mark_write(frames, frames_end, text, note_file)

                now = time.time()
                if (now - last >= REPORT_PERIOD_SEC and state["count"]
                        and not pause.is_set()):
                    report_print(now - last)
                    last = now
        except KeyboardInterrupt:
            status = "stop"
        except (serial.SerialException, OSError) as error:
            status = "cable"
            print(f"error | serial port lost: {error}", flush=True)
    try:
        port.close()
    except (serial.SerialException, OSError):
        pass

    # NOTE: meta.json -> totals of the session, read back the WAV length
    info = soundfile.info(session_dir / "audio.wav")
    meta.update({
        "status": status, "seconds": round(info.duration, 2),
        "samples": info.frames, "total": state["total"],
        "lost": state["lost"], "dup": state["dup"],
        "reset": state["reset"], "clips": state["clips"],
    })
    meta_write(session_dir, meta)
    print(f"file  | audio.wav | {info.duration:.1f} s"
          f" | {info.frames} samples", flush=True)
    print(f"exit  | {status} | total {state['total']}"
          f" | lost {state['lost']} | dup {state['dup']}"
          f" | reset {state['reset']} | clip {state['clips']}", flush=True)


if __name__ == "__main__":
    main()
