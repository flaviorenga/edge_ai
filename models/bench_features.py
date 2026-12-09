# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

from pathlib import Path

import numpy as np
import soundfile as sf

from front_end import (FRAME, FS_OUT_HZ, HOP, LOG_FLOOR, SCRIPT_DIR, log_mel,
                       mel_matrix)

DATA_DIR = SCRIPT_DIR / "data" / "s12"
OUT_DIR = SCRIPT_DIR / "data" / "bench"
SESSIONS = ("s1", "s2", "s3", "s4")
KINDS = ("background", "normal", "intake", "medium", "tape")
SAMPLE_SCALE = 4.0          # WAV int16 = 4 x ADC code
SKIP_SEC = 30.0             # [s] fan switch and start at the head of a file
NOTE_MARGIN_SEC = 5.0       # [s] extra time on each side of a note
CHUNK = 20000               # frames per FFT batch (memory)


def mel_fast(
    samples: np.ndarray,
    weights: np.ndarray
) -> np.ndarray:

    # NOTE: same math as front_end.log_mel, in batches of CHUNK frames
    #       -> (MEL_BANDS, count) float32
    hann = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(FRAME) / FRAME)
    count = 1 + (len(samples) - FRAME) // HOP
    image = np.zeros((weights.shape[0], count), dtype=np.float32)
    for first in range(0, count, CHUNK):
        last = min(first + CHUNK, count)
        index = (np.arange(first, last)[:, None] * HOP
                 + np.arange(FRAME)[None, :])
        part = samples[index]
        part = (part - part.mean(axis=1, keepdims=True)) * hann
        power = np.abs(np.fft.rfft(part, axis=1)) ** 2
        image[:, first:last] = np.log(power @ weights.T + LOG_FLOOR).T
    return image


def note_read(
    path: Path
) -> list:

    # NOTE: note.txt lines "mm:ss mm:ss text" -> [(start s, end s, text)]
    spans = []
    if not path.exists():
        return spans
    for line in path.read_text().splitlines():
        parts = line.split(maxsplit=2)
        if len(parts) < 2:
            continue
        times = []
        for stamp in parts[:2]:
            minute, second = stamp.split(":")
            times.append(60.0 * int(minute) + float(second))
        spans.append((times[0], times[1], parts[2] if len(parts) > 2 else ""))
    return spans


def keep_mask(
    count: int,
    spans: list
) -> np.ndarray:

    # NOTE: frame k covers [k HOP, k HOP + FRAME) samples -> drop it if it
    #       starts before SKIP_SEC or touches a note +- NOTE_MARGIN_SEC
    start = np.arange(count) * HOP / FS_OUT_HZ
    stop = start + FRAME / FS_OUT_HZ
    keep = start >= SKIP_SEC
    for first, last, _ in spans:
        keep &= ((stop <= first - NOTE_MARGIN_SEC)
                 | (start >= last + NOTE_MARGIN_SEC))
    return keep


def main() -> None:

    weights = mel_matrix()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    check = None
    for session in SESSIONS:
        for kind in KINDS:
            folders = sorted(DATA_DIR.glob(f"s12_*_{session}_{kind}"))
            if len(folders) != 1:
                print(f"skip  | {session}_{kind} | {len(folders)} folders",
                      flush=True)
                continue
            data, rate = sf.read(folders[0] / "audio.wav", dtype="int16")
            if rate != FS_OUT_HZ:
                raise SystemExit(f"{session}_{kind}: rate {rate} Hz")
            samples = data.astype(np.float64) / SAMPLE_SCALE
            image = mel_fast(samples, weights)
            spans = note_read(folders[0] / "note.txt")
            keep = keep_mask(image.shape[1], spans)
            np.savez(OUT_DIR / f"{session}_{kind}.npz", mel=image,
                     keep=keep)
            if check is None:
                # NOTE: first file -> batch math vs front_end.log_mel
                ref = log_mel(samples[:FRAME + 99 * HOP], weights)
                check = float(np.abs(ref - image[:, :100]).max())
            sec = image.shape[1] * HOP / FS_OUT_HZ
            print(f"file  | {session}_{kind:10s} | frames {image.shape[1]:6d}"
                  f" | {sec:6.1f} s | keep {keep.mean() * sec:6.1f} s"
                  f" | notes {len(spans)}", flush=True)
    print(f"check | batch vs front_end.log_mel | max diff {check:.1e}",
          flush=True)


if __name__ == "__main__":
    main()
