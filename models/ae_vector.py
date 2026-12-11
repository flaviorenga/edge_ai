# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import sys

import numpy as np
import onnxruntime as ort

from ae_train import CONTEXT, INPUT_SIZE
from front_end import MEL_BANDS, c_array
from paths import (BENCH_AE_DIR, BENCH_FEATURES_DIR, DCASE_AE_DIR,
                   DCASE_FEATURES_DIR, S13_INC_DIR)

ROW = 0                     # window of the validate file for test 1
CLIP = 0                    # DCASE test clip for test 2 (dcase mode)
FRAMES = 20                 # raw log-Mel frames of test 2 -> 16 windows
ALARM_PCT = 99.0            # board threshold = percentile (bench mode)
SEC_WINDOWS = 98            # windows per decision (~1 s, as on the board)
SESSIONS = ("s1", "s2", "s3", "s4")

NORM_PATH = S13_INC_DIR / "ae_norm.h"
TEST_PATH = S13_INC_DIR / "ae_test_vector.h"


def norm_write(
    mean: np.ndarray,
    std: np.ndarray,
    thresh: float
) -> None:

    # NOTE: band mean and std of the train set -> the board scales each
    #       log-Mel band as (mel - mean) / std, same as in training;
    #       AE_THRESHOLD -> alarm when the ~1 s mean score is above it
    lines = [
        "/* ae_norm.h -> made by models/ae_vector.py, do not edit */",
        "",
        "#ifndef AE_NORM_H",
        "#define AE_NORM_H",
        "",
        f"#define AE_CONTEXT        {CONTEXT}",
        f"#define AE_BANDS          {MEL_BANDS}",
        f"#define AE_THRESHOLD      {thresh:.9e}f",
        "",
    ]
    lines += c_array("ae_band_mean", mean, "[AE_BANDS]")
    lines += c_array("ae_band_std", std, "[AE_BANDS]")
    lines.append("#endif")
    NORM_PATH.write_text("\n".join(lines) + "\n")


def test_write(
    row: np.ndarray,
    out: np.ndarray,
    score: float,
    mel: np.ndarray,
    clip_score: float
) -> None:

    # NOTE: test 1 -> one window in, int8 ONNX out, score
    #       test 2 -> FRAMES raw log-Mel frames, mean score of the windows
    lines = [
        "/* ae_test_vector.h -> made by models/ae_vector.py, do not edit */",
        "",
        "#ifndef AE_TEST_VECTOR_H",
        "#define AE_TEST_VECTOR_H",
        "",
        f"#define AE_TEST_SIZE        {INPUT_SIZE}",
        f"#define AE_TEST_ROW         {ROW}",
        f"#define AE_TEST_SCORE       {score:.9e}f",
        f"#define AE_TEST_CLIP        {CLIP}",
        f"#define AE_TEST_FRAMES      {FRAMES}",
        f"#define AE_TEST_BANDS       {MEL_BANDS}",
        f"#define AE_TEST_CLIP_SCORE  {clip_score:.9e}f",
        "",
    ]
    lines += c_array("ae_test_input", row, "[AE_TEST_SIZE]")
    lines += c_array("ae_test_output", out, "[AE_TEST_SIZE]")
    lines += c_array("ae_test_mel", mel, "[AE_TEST_FRAMES][AE_TEST_BANDS]")
    lines.append("#endif")
    TEST_PATH.write_text("\n".join(lines) + "\n")


def window_score(
    session: ort.InferenceSession,
    row: np.ndarray
) -> tuple:

    # NOTE: one window -> int8 ONNX output and mean square error
    out = session.run(None, {"input": row[None, :]})[0][0].astype(np.float32)
    return out, float(np.mean((out.astype(np.float64) - row) ** 2))


def board_threshold(
    session: ort.InferenceSession,
    mean: np.ndarray,
    std: np.ndarray
) -> tuple:

    # NOTE: same clean train seconds as bench_final.py, scored by the int8
    #       model the board runs -> ALARM_PCT percentile
    seconds = []
    for name in SESSIONS:
        data = np.load(BENCH_FEATURES_DIR / f"{name}_normal.npz")
        frames = ((data["mel"].T - mean) / std).astype(np.float32)
        valid = np.lib.stride_tricks.sliding_window_view(
            data["keep"], CONTEXT).all(axis=1)
        for first in range(0, len(valid) - SEC_WINDOWS + 1, SEC_WINDOWS):
            if not valid[first:first + SEC_WINDOWS].all():
                continue
            scores = [window_score(session,
                                   frames[t:t + CONTEXT].reshape(-1))[1]
                      for t in range(first, first + SEC_WINDOWS)]
            seconds.append(np.mean(scores))
    return float(np.percentile(seconds, ALARM_PCT)), len(seconds)


def main() -> None:

    # NOTE: python ae_vector.py [dcase | bench], default dcase
    mode = sys.argv[1] if len(sys.argv) > 1 else "dcase"
    if mode == "bench":
        model_path = BENCH_AE_DIR / "bench_ae_int8.onnx"
        norm = np.load(BENCH_AE_DIR / "bench_ae_norm.npz")
        val_path = BENCH_AE_DIR / "bench_ae_val.npz"
    else:
        model_path = DCASE_AE_DIR / "ae_fan_int8.onnx"
        norm = np.load(DCASE_AE_DIR / "ae_fan_norm.npz")
        val_path = DCASE_AE_DIR / "ae_fan_val.npz"
    session = ort.InferenceSession(str(model_path))
    mean = norm["band_mean"].astype(np.float32).reshape(-1)
    std = norm["band_std"].astype(np.float32).reshape(-1)
    print(f"model | {mode} | {model_path.name} | std {std.min():.3f} .."
          f" {std.max():.3f}", flush=True)

    # NOTE: test 1 -> one window of the validate file
    rows = np.load(val_path)["m_inputs_1"]
    row = rows[ROW].reshape(-1).astype(np.float32)
    out, score = window_score(session, row)
    print(f"test1 | row {ROW} | score {score:.6f}", flush=True)

    # NOTE: test 2 -> raw frames, float32 scale as on the board, then
    #       windows frame after frame with step 1, as in training
    if mode == "bench":
        data = np.load(BENCH_FEATURES_DIR / "s4_normal.npz")
        keep = data["keep"]
        start = next(t for t in range(len(keep) - FRAMES)
                     if keep[t:t + FRAMES].all())
        mel = data["mel"][:, start:start + FRAMES].T.astype(np.float32)
        label = f"s4_normal frame {start}"
    else:
        data = np.load(DCASE_FEATURES_DIR / "fan_logmel.npz")
        picks = np.flatnonzero(data["split"] == "test")
        mel = data["images"][picks[CLIP], :, :FRAMES].T.astype(np.float32)
        label = f"clip {CLIP} {data['label'][picks[CLIP]]}"
    scaled = (mel - mean) / std
    scores = [window_score(session, scaled[t:t + CONTEXT].reshape(-1))[1]
              for t in range(FRAMES - CONTEXT + 1)]
    clip_score = float(np.mean(scores))
    print(f"test2 | {label} | frames {FRAMES} | windows {len(scores)}"
          f" | score {clip_score:.6f}", flush=True)

    # NOTE: board threshold from the int8 model, dcase mode -> none
    thresh = 0.0
    if mode == "bench":
        thresh, count = board_threshold(session, mean, std)
        print(f"thr   | int8 | {ALARM_PCT:.0f}th pct of {count} seconds"
              f" | {thresh:.4f} | float {float(norm['threshold']):.4f}",
              flush=True)

    norm_write(mean, std, thresh)
    test_write(row, out, score, mel, clip_score)
    for path in (NORM_PATH, TEST_PATH):
        print(f"file  | {path.name} | {path.stat().st_size / 1000.0:.1f} kB",
              flush=True)


if __name__ == "__main__":
    main()
