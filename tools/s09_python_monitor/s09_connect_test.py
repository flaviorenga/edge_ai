import asyncio

from bleak import BleakClient, BleakScanner

COMPANY_ID = 0xFFFF
RESULT_SIZE = 20
COMMAND_UUID = '5a0b0003-7c2e-4d9f-8e31-b6a4c2f90d17'
COMMAND_VALUE = b'\x01'
SCAN_TIMEOUT_S = 30.0
CONNECT_TIMEOUT_S = 15.0


def is_board(device, adv):
    data = adv.manufacturer_data.get(COMPANY_ID)
    return data is not None and len(data) == RESULT_SIZE


async def main():
    print('scan | S09 advertising', flush=True)
    device = await BleakScanner.find_device_by_filter(
        is_board, timeout=SCAN_TIMEOUT_S)
    if device is None:
        print('scan | S09 absent', flush=True)
        return
    print(f'scan | found {device.address}', flush=True)

    print(f'connect | try for {CONNECT_TIMEOUT_S:.0f} s', flush=True)
    try:
        async with BleakClient(device, timeout=CONNECT_TIMEOUT_S) as client:
            print('connect | UP (unexpected)', flush=True)
            await client.write_gatt_char(COMMAND_UUID, COMMAND_VALUE,
                                         response=True)
            print('command | sent (unexpected)', flush=True)
    except Exception as error:
        print(f'connect | refused ({type(error).__name__})', flush=True)


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print('exit', flush=True)
