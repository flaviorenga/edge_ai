"""S10 monitor: FFT results from the STWIN.box over Wi-Fi (UDP).

Usage: python s10_wifi_monitor.py
Ctrl+C = exit.

Data line: one UDP packet of 20 bytes per acquisition (wake), with the time
           from the previous data line, like the UART monitor.
Lost line: printed when one or more wake numbers are missing.
"""
import socket
import struct
import time

PORT = 5010
RESULT_FORMAT = '<Iffff'
RESULT_SIZE = 20


def main():
    receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    receiver.bind(('', PORT))
    print(f'udp | listen on port {PORT} | Ctrl+C = exit', flush=True)

    last_wake = None
    last_time = None
    while True:
        data, (sender_ip, _) = receiver.recvfrom(64)
        now = time.time()
        if len(data) != RESULT_SIZE:
            print(f'   skip | {len(data)} bytes from {sender_ip}', flush=True)
            continue

        wake, rms_time, rms_low, rms_mid, rms_ultra = struct.unpack(
            RESULT_FORMAT, data)
        if last_wake is not None and wake > last_wake + 1:
            print(f'   lost | {wake - last_wake - 1} wake missing', flush=True)

        step = 0.0 if last_time is None else now - last_time
        print(f'{step:6.2f} s | wake {wake} | time {rms_time:.2f}'
              f' | low {rms_low:.2f} | mid {rms_mid:.2f}'
              f' | ultra {rms_ultra:.2f} | from {sender_ip}', flush=True)
        last_wake = wake
        last_time = now


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('exit', flush=True)
