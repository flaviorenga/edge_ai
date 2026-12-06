# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

from pathlib import Path

import numpy as np
from scipy import signal

FS_HZ = 200000          # [Hz] ADC rate, as in S06-S11
BLOCK_SIZE = 2048       # DMA block (10.24 ms)
ADC_MID_CODE = 8192.0   # mid scale of the 14 bit ADC

FIR_TAPS = 86           # Kaiser formula says 82 -> only -58.9 dB
FIR_ATTEN_DB = 60.0     # [dB] Kaiser target
PASS_HZ = 8000.0        # [Hz] top of the band the network sees
STOP_HZ = 17000.0       # [Hz] start of the full stop band
DECIM = 8
FS_OUT_HZ = FS_HZ // DECIM          # [Hz] 25 kHz
HOP = BLOCK_SIZE // DECIM           # 256 samples = one DMA block

FRAME = 512             # STFT window (20.48 ms)
MEL_BANDS = 64
MEL_LOW_HZ = 50.0       # [Hz]
MEL_HIGH_HZ = 8000.0    # [Hz]
PATCH_FRAMES = 96       # 96 frames = 0.98 s
LOG_FLOOR = 1e-6

HANN = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(FRAME) / FRAME)

SCRIPT_DIR = Path(__file__).resolve().parent
HEADER_PATH = SCRIPT_DIR / "front_end.h"


# ------------------------------
# FIR FILTER AND DECIMATION
# ---------------

def fir_taps() -> np.ndarray:

    # NOTE: Kaiser low-pass, cut in the middle of PASS_HZ and STOP_HZ
    beta = signal.kaiser_beta(FIR_ATTEN_DB)
    cut_hz = (PASS_HZ + STOP_HZ) / 2.0
    return signal.firwin(FIR_TAPS, cut_hz, window=("kaiser", beta),
                         fs=FS_HZ)


def fir_decimate(
    codes: np.ndarray,
    taps: np.ndarray
) -> np.ndarray:

    # NOTE: same as arm_fir_decimate_f32 -> codes minus mid scale, zero
    #       start state, keep the output at input index 0, DECIM, ...
    #       (index check against the cmsisdsp Python package)
    low = signal.lfilter(taps, 1.0, codes.astype(np.float64) - ADC_MID_CODE)
    return low[::DECIM]


# ------------------------------
# MEL SPECTROGRAM
# ---------------

def hz_to_mel(
    hz: np.ndarray
) -> np.ndarray:

    # NOTE: HTK formula -> one line, the same in C
    return 2595.0 * np.log10(1.0 + hz / 700.0)


def mel_to_hz(
    mel: np.ndarray
) -> np.ndarray:

    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def mel_matrix(
    frame: int = FRAME
) -> np.ndarray:

    # NOTE: MEL_BANDS triangles, edges at even steps on the Mel scale,
    #       peak 1, no area scale -> shape (MEL_BANDS, frame // 2 + 1)
    edges_hz = mel_to_hz(np.linspace(hz_to_mel(MEL_LOW_HZ),
                                     hz_to_mel(MEL_HIGH_HZ),
                                     MEL_BANDS + 2))
    bin_hz = np.arange(frame // 2 + 1) * FS_OUT_HZ / frame
    weights = np.zeros((MEL_BANDS, frame // 2 + 1))
    for m in range(MEL_BANDS):
        low, top, high = edges_hz[m], edges_hz[m + 1], edges_hz[m + 2]
        rise = (bin_hz - low) / (top - low)
        fall = (high - bin_hz) / (high - top)
        weights[m] = np.maximum(0.0, np.minimum(rise, fall))
    return weights


def log_mel(
    samples: np.ndarray,
    weights: np.ndarray,
    frame: int = FRAME
) -> np.ndarray:

    # NOTE: frame t = samples [t HOP, t HOP + frame) -> mean out, Hann,
    #       power spectrum, Mel sum, natural log
    #       (frame other than FRAME -> only for the 512 vs 1024 check)
    hann = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(frame) / frame)
    count = 1 + (len(samples) - frame) // HOP
    image = np.zeros((MEL_BANDS, count))
    for t in range(count):
        part = samples[t * HOP:t * HOP + frame]
        power = np.abs(np.fft.rfft((part - part.mean()) * hann)) ** 2
        image[:, t] = np.log(weights @ power + LOG_FLOOR)
    return image


def front_end(
    codes: np.ndarray,
    taps: np.ndarray,
    weights: np.ndarray
) -> np.ndarray:

    # NOTE: ADC codes at 200 kHz -> log-Mel image (MEL_BANDS, frames)
    return log_mel(fir_decimate(codes, taps), weights)


# ------------------------------
# C HEADER
# ---------------

def c_array(
    name: str,
    values: np.ndarray,
    shape: str
) -> list:

    # NOTE: float32 with 9 digits -> the C float reads back the same bits,
    #       unused attribute -> no warning for a table a firmware skips,
    #       one brace pair per row of a 2D table (no -Wmissing-braces)
    lines = [f"static const float {name}{shape}"
             f" __attribute__((unused)) = {{"]
    for row in np.atleast_2d(values.astype(np.float32)):
        if values.ndim == 2:
            lines.append("    {")
        for i in range(0, row.size, 4):
            text = ", ".join(f"{v:.9e}f" for v in row[i:i + 4])
            lines.append(f"    {text},")
        if values.ndim == 2:
            lines.append("    },")
    lines.append("};")
    lines.append("")
    return lines


def header_write(
    taps: np.ndarray,
    weights: np.ndarray
) -> None:

    # NOTE: CMSIS wants the taps in reverse order -> write them back to front
    lines = [
        "/* front_end.h -> made by models/front_end.py, do not edit */",
        "",
        "#ifndef FRONT_END_H",
        "#define FRONT_END_H",
        "",
        f"#define FE_FS_HZ          {FS_HZ}",
        f"#define FE_DECIM          {DECIM}",
        f"#define FE_ADC_MID_CODE   {ADC_MID_CODE:.1f}f",
        f"#define FE_HOP            {HOP}",
        f"#define FE_FRAME          {FRAME}",
        f"#define FE_FIR_TAPS       {FIR_TAPS}",
        f"#define FE_MEL_BANDS      {MEL_BANDS}",
        f"#define FE_MEL_BINS       {FRAME // 2 + 1}",
        f"#define FE_PATCH_FRAMES   {PATCH_FRAMES}",
        f"#define FE_LOG_FLOOR      {LOG_FLOOR:.1e}f",
        "",
    ]
    lines += c_array("fe_fir_taps", taps[::-1], "[FE_FIR_TAPS]")
    lines += c_array("fe_hann", HANN, "[FE_FRAME]")
    lines += c_array("fe_mel", weights, "[FE_MEL_BANDS][FE_MEL_BINS]")
    lines.append("#endif")
    HEADER_PATH.write_text("\n".join(lines) + "\n")


def header_check(
    taps: np.ndarray,
    weights: np.ndarray
) -> float:

    # NOTE: read the numbers back from the file, compare with float32
    text = HEADER_PATH.read_text()
    values = []
    for name in ("fe_fir_taps", "fe_hann", "fe_mel"):
        body = text.split(name, 1)[1].split("= {", 1)[1].split("};", 1)[0]
        body = body.replace("{", "").replace("}", "")
        values.append(np.array([float(v.strip().rstrip("f"))
                                for v in body.split(",") if v.strip()],
                               dtype=np.float32))
    tables = (taps[::-1], HANN, weights.ravel())
    return max(float(np.abs(read - table.astype(np.float32)).max())
               for read, table in zip(values, tables))


# ------------------------------
# SELF TEST
# ---------------

def tone_codes(
    freq_hz: float,
    amplitude: float,
    count: int
) -> np.ndarray:

    # NOTE: sine around mid scale, round to integer codes like the ADC
    t = np.arange(count) / FS_HZ
    return np.round(8192.0 + amplitude * np.sin(2.0 * np.pi * freq_hz * t))


def main() -> None:

    taps = fir_taps()
    freq_hz, gain = signal.freqz(taps, worN=8192, fs=FS_HZ)
    gain_db = 20.0 * np.log10(np.maximum(np.abs(gain), 1e-12))
    ripple_db = np.abs(gain_db[freq_hz <= PASS_HZ]).max()
    stop_db = gain_db[freq_hz >= STOP_HZ].max()
    print(f"fir   | taps {len(taps)} | sum {taps.sum():.6f}"
          f" | pass ripple {ripple_db:.3f} dB | stop {stop_db:.1f} dB",
          flush=True)

    weights = mel_matrix()
    width = (weights > 0).sum(axis=1)
    print(f"mel   | bands {MEL_BANDS} | bins {weights.shape[1]}"
          f" | bins per band {width.min()}-{width.max()}", flush=True)

    # NOTE: one patch = PATCH_FRAMES frames -> DMA blocks at 200 kHz
    samples = FRAME + (PATCH_FRAMES - 1) * HOP
    blocks = samples // HOP
    count = blocks * BLOCK_SIZE
    image = front_end(tone_codes(1000.0, 100.0, count), taps, weights)
    print(f"chain | blocks {blocks} | codes {count} | 25 kHz {count // DECIM}"
          f" | image {image.shape}", flush=True)

    # NOTE: same amplitude, three tones -> level of the loudest band
    base = None
    for tone_hz in (1000.0, 14000.0, 30000.0):
        image = front_end(tone_codes(tone_hz, 100.0, count), taps, weights)
        level = image.mean(axis=1)
        band = int(np.argmax(level))
        if base is None:
            base = level.max()
        drop_db = 10.0 * np.log10(np.e) * (level.max() - base)
        print(f"tone  | {tone_hz / 1000.0:4.1f} kHz | band {band:2d}"
              f" | level {level.max():6.2f} | vs 1 kHz {drop_db:+6.1f} dB",
              flush=True)

    # NOTE: tables for the firmware -> C header, then read back
    header_write(taps, weights)
    text_kb = HEADER_PATH.stat().st_size / 1000.0
    flash_kb = 4 * (taps.size + HANN.size + weights.size) / 1000.0
    print(f"file  | {HEADER_PATH.name} | text {text_kb:.0f} kB"
          f" | flash {flash_kb:.1f} kB | sym {np.allclose(taps, taps[::-1])}"
          f" | diff {header_check(taps, weights):.1e}", flush=True)


if __name__ == "__main__":
    main()
