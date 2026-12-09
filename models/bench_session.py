# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

from front_end import FS_OUT_HZ, SCRIPT_DIR, log_mel, mel_matrix

DATA_DIR = SCRIPT_DIR / "data" / "s12"
SAMPLE_SCALE = 4.0          # WAV int16 = 4 x ADC code
SKIP_SEC = 15.0             # [s] fan start after the recorder starts
SEG_SEC = 60.0              # [s] length of each checked segment
BPF_LOW_HZ = 110.0          # [Hz] search band of the blade pass line
BPF_HIGH_HZ = 170.0         # [Hz] (Low ~ 137 Hz in phase 1)
TAPE_BANDS = (6, 7)         # Mel bands of the tape line at Low
ANOMALY_KINDS = ("intake", "medium", "tape")


def folder_read(
    folder: Path
) -> np.ndarray:

    # NOTE: audio.wav of one recording -> samples in ADC codes
    data, rate = sf.read(folder / "audio.wav", dtype="int16")
    if rate != FS_OUT_HZ:
        raise SystemExit(f"{folder.name}: rate {rate} Hz")
    return data.astype(np.float64) / SAMPLE_SCALE


def wav_read(
    session: str,
    kind: str,
    need: bool = True
) -> np.ndarray:

    # NOTE: one folder per recording -> s12_<stamp>_<session>_<kind>
    #       need False -> None when the recording does not exist
    folders = sorted(DATA_DIR.glob(f"s12_*_{session}_{kind}"))
    if not folders and not need:
        return None
    if len(folders) != 1:
        raise SystemExit(f"{session}_{kind}: {len(folders)} folders")
    return folder_read(folders[0])


def segment_check(
    part: np.ndarray,
    weights: np.ndarray
) -> tuple:

    # NOTE: 0.125 Hz bins -> blade pass peak, rms, mean log-Mel per band
    freq, power = signal.welch(part - part.mean(), fs=FS_OUT_HZ,
                               nperseg=8 * FS_OUT_HZ)
    band = (freq >= BPF_LOW_HZ) & (freq <= BPF_HIGH_HZ)
    bpf_hz = freq[band][np.argmax(power[band])]
    rms = float(np.sqrt(np.mean((part - part.mean()) ** 2)))
    mel = log_mel(part, weights).mean(axis=1)
    return bpf_hz, rms, mel


def diff_print(
    base: tuple,
    test: tuple,
    head: str
) -> None:

    # NOTE: log-Mel is a natural log of power -> x 10 / ln 10 = dB
    to_db = 10.0 / np.log(10.0)
    mel_db = to_db * (test[2] - base[2])
    print(f"diff  | {head} {test[0] - base[0]:+.3f} Hz"
          f" | mel 6-7 {mel_db[list(TAPE_BANDS)].mean():+.1f} dB"
          f" | top band {int(np.argmax(mel_db))}"
          f" {mel_db.max():+.1f} dB", flush=True)


def pair_check(
    base_dir: Path,
    test_dir: Path,
    weights: np.ndarray
) -> None:

    # NOTE: one minute of each folder, from SKIP_SEC -> test vs base
    seg = int(SEG_SEC * FS_OUT_HZ)
    skip = int(SKIP_SEC * FS_OUT_HZ)
    found = []
    for folder in (base_dir, test_dir):
        part = folder_read(folder)[skip:skip + seg]
        found.append(segment_check(part, weights))
        bpf_hz, rms, mel = found[-1]
        print(f"seg   | {folder.name} | {len(part) / FS_OUT_HZ:.0f} s"
              f" | bpf {bpf_hz:7.3f} Hz | rms {rms:6.2f} code"
              f" | mel 6-7 {mel[list(TAPE_BANDS)].mean():6.2f}", flush=True)
    diff_print(found[0], found[1], "test vs base")


def main() -> None:

    # NOTE: python bench_session.py s1
    #       python bench_session.py pair <base folder> <test folder>
    weights = mel_matrix()
    if len(sys.argv) == 4 and sys.argv[1] == "pair":
        pair_check(Path(sys.argv[2]), Path(sys.argv[3]), weights)
        return
    session = sys.argv[1] if len(sys.argv) > 1 else "s1"
    seg = int(SEG_SEC * FS_OUT_HZ)
    skip = int(SKIP_SEC * FS_OUT_HZ)

    quiet = wav_read(session, "background")
    print(f"file  | {session}_background | {len(quiet) / FS_OUT_HZ:.1f} s"
          f" | rms {np.std(quiet):.2f} code", flush=True)

    # NOTE: normal start and end, then the last minute of each anomaly
    normal = wav_read(session, "normal")
    parts = {"start": normal[skip:skip + seg],
             "end": normal[-seg:]}
    for kind in ANOMALY_KINDS:
        data = wav_read(session, kind, need=False)
        if data is not None:
            parts[kind] = data[-seg:]
    found = {}
    for name, part in parts.items():
        found[name] = segment_check(part, weights)
        bpf_hz, rms, mel = found[name]
        print(f"seg   | {name:6s} | bpf {bpf_hz:7.3f} Hz | rms {rms:6.2f} code"
              f" | mel 6-7 {mel[list(TAPE_BANDS)].mean():6.2f}", flush=True)

    print(f"diff  | warm up {found['end'][0] - found['start'][0]:+.3f} Hz",
          flush=True)
    for kind in ANOMALY_KINDS:
        if kind in found:
            diff_print(found["end"], found[kind], f"{kind:6s} vs end")


if __name__ == "__main__":
    main()
