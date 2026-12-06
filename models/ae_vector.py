# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import numpy as np
import onnxruntime as ort

from ae_train import AE_DIR, CONTEXT, DCASE_DIR, INPUT_SIZE
from front_end import MEL_BANDS, SCRIPT_DIR, c_array

ROW = 0                     # window of ae_fan_val.npz for test 1
CLIP = 0                    # test clip of fan_logmel.npz for test 2
FRAMES = 20                 # raw log-Mel frames of test 2 -> 16 windows

INC_DIR = (SCRIPT_DIR.parent / "firmware" / "s13_ADC_mic_DMA_FIR_AE"
           / "Core" / "Inc")
NORM_PATH = INC_DIR / "ae_norm.h"
TEST_PATH = INC_DIR / "ae_test_vector.h"


def norm_write(
    mean: np.ndarray,
    std: np.ndarray
) -> None:

    # NOTE: band mean and std of the train set -> the board scales each
    #       log-Mel band as (mel - mean) / std, same as in training
    lines = [
        "/* ae_norm.h -> made by models/ae_vector.py, do not edit */",
        "",
        "#ifndef AE_NORM_H",
        "#define AE_NORM_H",
        "",
        f"#define AE_CONTEXT        {CONTEXT}",
        f"#define AE_BANDS          {MEL_BANDS}",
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


def main() -> None:

    session = ort.InferenceSession(str(AE_DIR / "ae_fan_int8.onnx"))
    norm = np.load(AE_DIR / "ae_fan_norm.npz")
    mean = norm["band_mean"].astype(np.float32).reshape(-1)
    std = norm["band_std"].astype(np.float32).reshape(-1)
    print(f"norm  | bands {mean.size} | mean {mean.min():+.2f} .."
          f" {mean.max():+.2f} | std {std.min():.3f} .. {std.max():.3f}",
          flush=True)

    # NOTE: test 1 -> same window as in step 2.9
    rows = np.load(AE_DIR / "ae_fan_val.npz")["m_inputs_1"]
    row = rows[ROW].reshape(-1).astype(np.float32)
    out, score = window_score(session, row)
    print(f"test1 | row {ROW} | score {score:.6f}", flush=True)

    # NOTE: test 2 -> raw frames, float32 scale as on the board, then
    #       windows frame after frame with step 1, as in training
    data = np.load(DCASE_DIR / "fan_logmel.npz")
    picks = np.flatnonzero(data["split"] == "test")
    mel = data["images"][picks[CLIP], :, :FRAMES].T.astype(np.float32)
    scaled = (mel - mean) / std
    scores = [window_score(session, scaled[t:t + CONTEXT].reshape(-1))[1]
              for t in range(FRAMES - CONTEXT + 1)]
    clip_score = float(np.mean(scores))
    print(f"test2 | clip {CLIP} | label {data['label'][picks[CLIP]]}"
          f" | frames {FRAMES} | windows {len(scores)}"
          f" | score {clip_score:.6f}", flush=True)

    norm_write(mean, std)
    test_write(row, out, score, mel, clip_score)
    for path in (NORM_PATH, TEST_PATH):
        print(f"file  | {path.name} | {path.stat().st_size / 1000.0:.1f} kB",
              flush=True)


if __name__ == "__main__":
    main()
