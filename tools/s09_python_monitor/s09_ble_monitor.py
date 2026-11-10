"""S09 monitor: BLE notifications from the STWIN.box and acquisition command.

Usage: python s09_ble_monitor.py
Enter = new acquisition on the board, Ctrl+C = exit.
"""
import asyncio
import struct
import sys
import threading
import time

from bleak import BleakClient, BleakScanner

DEVICE_NAME = 'S09'
RESULT_UUID = '5a0b0002-7c2e-4d9f-8e31-b6a4c2f90d17'
COMMAND_UUID = '5a0b0003-7c2e-4d9f-8e31-b6a4c2f90d17'
COMMAND_VALUE = b'\x01'
RESULT_FORMAT = '<Iffff'
SCAN_TIMEOUT_S = 30.0
QUEUE_TIMEOUT_S = 1.0

last_time = time.time()


def on_result(characteristic, data):
    global last_time
    now = time.time()
    wake, rms_time, rms_low, rms_mid, rms_ultra = struct.unpack(
        RESULT_FORMAT, bytes(data))
    print(f'{now - last_time:6.2f} s | wake {wake} | time {rms_time:.2f}'
          f' | low {rms_low:.2f} | mid {rms_mid:.2f}'
          f' | ultra {rms_ultra:.2f}', flush=True)
    last_time = now


def read_keys(loop, command_queue):
    for _ in sys.stdin:
        loop.call_soon_threadsafe(command_queue.put_nowait, 1)


async def main():
    loop = asyncio.get_running_loop()
    command_queue = asyncio.Queue()
    threading.Thread(target=read_keys, args=(loop, command_queue),
                     daemon=True).start()

    print(f'scan | {DEVICE_NAME}', flush=True)
    device = await BleakScanner.find_device_by_name(DEVICE_NAME,
                                                    timeout=SCAN_TIMEOUT_S)
    if device is None:
        print(f'scan | {DEVICE_NAME} absent', flush=True)
        return

    async with BleakClient(device) as client:
        await client.start_notify(RESULT_UUID, on_result)
        print('link | up | Enter = new acquisition | Ctrl+C = exit',
              flush=True)
        while client.is_connected:
            try:
                await asyncio.wait_for(command_queue.get(),
                                       timeout=QUEUE_TIMEOUT_S)
            except asyncio.TimeoutError:
                continue
            await client.write_gatt_char(COMMAND_UUID, COMMAND_VALUE,
                                         response=True)
            print('command | sent', flush=True)
    print('link | down', flush=True)


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print('exit', flush=True)
