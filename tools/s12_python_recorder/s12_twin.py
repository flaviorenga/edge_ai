# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import struct
import sys
from pathlib import Path

import numpy as np
import serial

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR.parents[1] / "models"))

from front_end import log_mel, mel_matrix

BAUD = 921600
HOP = 256
MEL_BANDS = 64
SAMPLE_SCALE = 4.0          # 4 LSB = 1 ADC code
DIFF_LIMIT = 1e-3           # acceptance of Phase 1

SYNC = struct.pack("<I", 0xC0DEFACE)
MEL_SYNC = struct.pack("<I", 0xC0DEF00D)
PACKET_SIZE = 16 + 2 * HOP
MEL_SIZE = 8 + 4 * MEL_BANDS
READ_TIMEOUT_SEC = 0.1


def port_find() -> str:

    ports = sorted(Path("/dev").glob("cu.usbmodem*"))
    if not ports:
        sys.exit("port | no /dev/cu.usbmodem*")
    return str(ports[0])


def packet_next(
    data: bytearray
) -> tuple:

    # NOTE: two kinds of packet -> audio (SYNC) and log-Mel (MEL_SYNC),
    #       a packet counts only if a marker sits right after it
    while True:
        starts = [i for i in (data.find(SYNC), data.find(MEL_SYNC)) if i >= 0]
        if not starts:
            return "", b""
        i = min(starts)
        kind = "audio" if data[i:i + 4] == SYNC else "mel"
        size = PACKET_SIZE if kind == "audio" else MEL_SIZE
        if len(data) < i + size + 4:
            return "", b""
        if data[i + size:i + size + 4] in (SYNC, MEL_SYNC):
            packet = bytes(data[i:i + size])
            del data[:i + size]
            return kind, packet
        del data[:i + 1]


def main() -> None:

    # NOTE: python s12_twin.py [frames to check]
    total = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    port_name = port_find()
    weights = mel_matrix()

    port = serial.Serial(port_name, BAUD, timeout=READ_TIMEOUT_SEC)
    port.reset_input_buffer()
    print(f"port | {port_name} | {BAUD} Bd | frames {total}", flush=True)

    data = bytearray()
    hops = {}
    count = 0
    worst = 0.0
    try:
        while count < total:
            data += port.read(8192)
            kind, packet = packet_next(data)
            while kind:
                block = struct.unpack_from("<I", packet, 4)[0]
                if kind == "audio":
                    hops[block] = np.frombuffer(packet, "<i2", HOP, 16)
                    hops.pop(block - 2, None)
                elif block - 1 in hops and block in hops:

                    # NOTE: same samples as the board -> hop before + hop now
                    frame = np.concatenate([hops[block - 1], hops[block]])
                    twin = log_mel(frame / SAMPLE_SCALE, weights)[:, 0]
                    board = np.frombuffer(packet, "<f4", MEL_BANDS, 8)
                    diff = float(np.abs(board - twin).max())
                    worst = max(worst, diff)
                    count += 1
                    print(f"twin | block {block} | diff {diff:.1e}"
                          f" | level {twin.mean():6.2f} | frame {count}",
                          flush=True)
                kind, packet = packet_next(data)
    except KeyboardInterrupt:
        pass
    port.close()

    verdict = "pass" if count and worst < DIFF_LIMIT else "fail"
    print(f"sum  | {count} frames | max diff {worst:.1e}"
          f" | limit {DIFF_LIMIT:.0e} | {verdict}", flush=True)


if __name__ == "__main__":
    main()
