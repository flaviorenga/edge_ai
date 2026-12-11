# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import sys
from pathlib import Path

import numpy as np
import soundfile
from scipy import signal

from front_end import FS_OUT_HZ, LOG_FLOOR, MEL_BANDS, log_mel, mel_matrix
from paths import DCASE_FEATURES_DIR, DCASE_RAW_DIR

DCASE_FS_HZ = 16000         # [Hz] rate of the DCASE clips
SAMPLE_SCALE = 4.0          # 4 LSB = 1 ADC code, as in the s12 WAV files
FLOOR_MARGIN = 3.0          # values below ln(LOG_FLOOR) + this -> floor


def clip_image(
    path: Path,
    weights: np.ndarray
) -> np.ndarray:

    # NOTE: 16 kHz -> 25 kHz with a polyphase filter (x 25 / 16), then the
    #       same log_mel as the board; the 200 kHz FIR is not needed here,
    #       the clip has no content above 8 kHz
    samples, fs_hz = soundfile.read(path, dtype="int16")
    assert fs_hz == DCASE_FS_HZ
    up = FS_OUT_HZ // 1000
    down = DCASE_FS_HZ // 1000
    audio = signal.resample_poly(samples.astype(np.float64), up, down)
    return log_mel(audio / SAMPLE_SCALE, weights).astype(np.float32)


def main() -> None:

    # NOTE: python dcase_features.py [machine, default fan]
    machine = sys.argv[1] if len(sys.argv) > 1 else "fan"
    files = sorted((DCASE_RAW_DIR / machine).rglob("*.wav"))
    if not files:
        sys.exit(f"data  | no wav in {DCASE_RAW_DIR / machine}")
    weights = mel_matrix()

    images = []
    tags = {"split": [], "domain": [], "label": [], "name": []}
    for count, path in enumerate(files, start=1):
        # NOTE: section_00_<domain>_<split>_<label>_<id>_<attributes>.wav
        parts = path.stem.split("_")
        tags["domain"].append(parts[2])
        tags["split"].append(parts[3])
        tags["label"].append(parts[4])
        tags["name"].append(path.name)
        images.append(clip_image(path, weights))
        if count % 200 == 0 or count == len(files):
            print(f"clip  | {count:4d} / {len(files)}", flush=True)

    images = np.stack(images)
    DCASE_FEATURES_DIR.mkdir(parents=True, exist_ok=True)
    target = DCASE_FEATURES_DIR / f"{machine}_logmel.npz"
    np.savez(target, images=images,
             **{key: np.array(value) for key, value in tags.items()})

    floor = np.log(LOG_FLOOR) + FLOOR_MARGIN
    print(f"image | {images.shape} | {images.dtype}"
          f" | {images.nbytes / 1e6:.0f} MB", flush=True)
    print(f"value | min {images.min():6.2f} | max {images.max():6.2f}"
          f" | nan {int(np.isnan(images).sum())}"
          f" | near floor {100.0 * np.mean(images < floor):.3f} %",
          flush=True)
    split = np.array(tags["split"])
    domain = np.array(tags["domain"])
    label = np.array(tags["label"])
    for name in ("train", "test"):
        for side in ("source", "target"):
            for kind in ("normal", "anomaly"):
                mask = (split == name) & (domain == side) & (label == kind)
                if not mask.any():
                    continue
                level = images[mask].mean(axis=(0, 2))
                print(f"group | {name:5s} | {side:6s} | {kind:7s}"
                      f" | {int(mask.sum()):4d} clips"
                      f" | mean {level.mean():6.2f}"
                      f" | bands {level.min():6.2f} .. {level.max():6.2f}",
                      flush=True)
    print(f"file  | {target.name} | bands {MEL_BANDS}"
          f" | frames {images.shape[2]}", flush=True)


if __name__ == "__main__":
    main()
