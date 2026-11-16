import asyncio
import struct
import time

from bleak import BleakScanner

COMPANY_ID = 0xFFFF
RESULT_FORMAT = '<Iffff'
RESULT_SIZE = 20
BURST_END_S = 3.0
CHECK_S = 0.5

state = {'wake': None, 'data_time': None,
         'first': 0.0, 'last': 0.0, 'packets': 0, 'open': False}


def connectable(adv):
    try:
        value = adv.platform_data[1].get('kCBAdvDataIsConnectable')
    except (AttributeError, IndexError, TypeError):
        return '?'
    return '?' if value is None else int(value)


def on_advert(device, adv):
    data = adv.manufacturer_data.get(COMPANY_ID)
    if data is None or len(data) != RESULT_SIZE:
        return
    now = time.time()
    wake, rms_time, rms_low, rms_mid, rms_ultra = struct.unpack(
        RESULT_FORMAT, bytes(data))

    if wake == state['wake']:
        state['packets'] += 1
        state['last'] = now
        return

    if state['open']:
        print_burst()
    if state['wake'] is not None and wake != state['wake'] + 1:
        print(f'   lost | {wake - state["wake"] - 1} wake missing', flush=True)

    step = 0.0 if state['data_time'] is None else now - state['data_time']
    print(f'{step:6.2f} s | wake {wake} | time {rms_time:.2f}'
          f' | low {rms_low:.2f} | mid {rms_mid:.2f}'
          f' | ultra {rms_ultra:.2f} | rssi {adv.rssi}'
          f' | conn {connectable(adv)}', flush=True)

    state.update(wake=wake, data_time=now, first=now, last=now,
                 packets=1, open=True)


def print_burst():
    print(f'  burst | wake {state["wake"]} | packets {state["packets"]}'
          f' | span {state["last"] - state["first"]:.2f} s', flush=True)
    state['open'] = False


async def main():
    print(f'scan | S09 advertising, company 0x{COMPANY_ID:04X}'
          ' | Ctrl+C = exit', flush=True)
    async with BleakScanner(detection_callback=on_advert):
        while True:
            await asyncio.sleep(CHECK_S)
            if state['open'] and time.time() - state['last'] > BURST_END_S:
                print_burst()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print('exit', flush=True)
