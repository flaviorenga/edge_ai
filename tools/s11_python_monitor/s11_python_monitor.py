# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import asyncio
import json
import struct
import time
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from bleak import BleakClient, BleakScanner

from s11_plot import panel_create, panel_update

DEVICE_NAME = "S11"
DATA_UUID = "5a0b0012-7c2e-4d9f-8e31-b6a4c2f90d17"

FS_HZ = 200000
BLOCK_SIZE = 2048
ADC_BITS = 14
VREF_VOLT = 2.75
PACKET_SAMPLES = 32
PACKETS_PER_BLOCK = BLOCK_SIZE // PACKET_SAMPLES
RECORD_FORMAT = "<Id"

SCAN_TIMEOUT_SEC = 30.0
REPORT_PERIOD_SEC = 1.0
STALL_SEC = 0.5

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR / "data"

state = {
    "next_count": None, "block": bytearray(), "blocks": 0, "bytes": 0,
    "lost": 0, "total": 0, "packet_size": 0, "file": None, "last": 0.0,
    "view": None, "view_id": 0,
}


def on_packet(
    characteristic,
    data: bytearray
) -> None:

    # NOTE: packet = uint32 counter + PACKET_SAMPLES uint16 codes

    count = struct.unpack_from("<I", data)[0]
    now = time.time()

    if state["next_count"] is not None and count < state["next_count"]:
        print(f"dup   | packet {count}", flush=True)
        return

    state["packet_size"] = len(data)
    state["bytes"] += len(data)

    if state["next_count"] is not None and now - state["last"] > STALL_SEC:
        print(f"stall | packet {count}"
              f" | gap {now - state['last']:.2f} s", flush=True)

    if state["next_count"] is not None and count != state["next_count"]:
        print(f"lost  | packet {state['next_count']}"
              f" | gap {now - state['last']:.2f} s", flush=True)
        state["lost"] += count - state["next_count"]
        state["block"].clear()
    state["next_count"] = count + 1
    state["last"] = now

    if count % PACKETS_PER_BLOCK == 0:
        state["block"].clear()
    state["block"] += data[4:]

    if (count % PACKETS_PER_BLOCK == PACKETS_PER_BLOCK - 1
            and len(state["block"]) == 2 * BLOCK_SIZE):
        state["file"].write(struct.pack(RECORD_FORMAT,
                                        count // PACKETS_PER_BLOCK,
                                        time.time()))
        state["file"].write(state["block"])
        state["blocks"] += 1
        state["total"] += 1
        state["view"] = bytes(state["block"])
        state["view_id"] = count // PACKETS_PER_BLOCK


async def main() -> None:

    print(f"scan | {DEVICE_NAME}", flush=True)
    device = await BleakScanner.find_device_by_filter(
        lambda device, advert: advert.local_name == DEVICE_NAME,
        timeout=SCAN_TIMEOUT_SEC
    )
    if device is None:
        print(f"scan | {DEVICE_NAME} absent", flush=True)
        return

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = DATA_DIR / f"s11_{stamp}"
    session_dir.mkdir(parents=True)

    async with BleakClient(device) as client:

        # NOTE: meta.json -> how to read blocks.bin
        meta = {
            "device": DEVICE_NAME, "start": stamp, "fs_hz": FS_HZ,
            "block_size": BLOCK_SIZE, "adc_bits": ADC_BITS,
            "vref_volt": VREF_VOLT, "mtu": client.mtu_size,
            "record": f"{RECORD_FORMAT} + {BLOCK_SIZE} x <H",
        }
        (session_dir / "meta.json").write_text(json.dumps(meta, indent=2))

        with open(session_dir / "blocks.bin", "wb") as blocks_file:
            state["file"] = blocks_file
            await client.start_notify(DATA_UUID, on_packet)
            print(f"link | up | mtu {client.mtu_size} | Ctrl+C = exit",
                  flush=True)
            print(f"data | {session_dir}", flush=True)

            figure, lines = panel_create()
            plt.show(block=False)

            last = time.time()
            while client.is_connected:
                await asyncio.sleep(REPORT_PERIOD_SEC)
                now = time.time()
                span = now - last
                print(f"{span:5.2f} s | packet {state['packet_size']} B"
                      f" | blocks {state['blocks'] / span:4.1f} /s"
                      f" | {state['bytes'] / span / 1000:5.1f} kB/s"
                      f" | lost {state['lost']}"
                      f" | total {state['total']}", flush=True)
                state["blocks"] = 0
                state["bytes"] = 0
                last = now

                # NOTE: panel -> last complete block, once per report
                if state["view"] is not None:
                    panel_update(figure, lines,
                                 np.frombuffer(state["view"], dtype="<u2"),
                                 state["view_id"])
                    plt.pause(0.05)

    print("link | down", flush=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print(f"exit | total {state['total']} blocks", flush=True)