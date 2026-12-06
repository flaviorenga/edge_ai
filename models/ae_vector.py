# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

from pathlib import Path

import numpy as np
import onnxruntime as ort

from front_end import c_array

ROW = 0                     # window of ae_fan_val.npz used for the test
INPUT_SIZE = 320            # 5 frames x 64 bands

SCRIPT_DIR = Path(__file__).resolve().parent
AE_DIR = SCRIPT_DIR / "data" / "ae"
HEADER_PATH = (SCRIPT_DIR.parent / "firmware" / "s13_ADC_mic_DMA_FIR_AE"
               / "Core" / "Inc" / "ae_test_vector.h")


def header_write(
    row: np.ndarray,
    out: np.ndarray,
    score: float
) -> None:

    # NOTE: one window in, the int8 ONNX output, the expected score
    lines = [
        "/* ae_test_vector.h -> made by models/ae_vector.py, do not edit */",
        "",
        "#ifndef AE_TEST_VECTOR_H",
        "#define AE_TEST_VECTOR_H",
        "",
        f"#define AE_TEST_SIZE      {INPUT_SIZE}",
        f"#define AE_TEST_ROW       {ROW}",
        f"#define AE_TEST_SCORE     {score:.9e}f",
        "",
    ]
    lines += c_array("ae_test_input", row, "[AE_TEST_SIZE]")
    lines += c_array("ae_test_output", out, "[AE_TEST_SIZE]")
    lines.append("#endif")
    HEADER_PATH.write_text("\n".join(lines) + "\n")


def main() -> None:

    rows = np.load(AE_DIR / "ae_fan_val.npz")["m_inputs_1"]
    row = rows[ROW].reshape(-1).astype(np.float32)
    session = ort.InferenceSession(str(AE_DIR / "ae_fan_int8.onnx"))
    out = session.run(None, {"input": row[None, :]})[0][0].astype(np.float32)

    # NOTE: score in float64, the board sums in float32 -> last digit only
    score = float(np.mean((out.astype(np.float64) - row) ** 2))
    print(f"row   | {ROW} of {len(rows)} | size {row.size}"
          f" | in {row.min():+.3f} .. {row.max():+.3f}", flush=True)
    print(f"onnx  | ae_fan_int8.onnx"
          f" | out {out.min():+.3f} .. {out.max():+.3f}"
          f" | score {score:.6f}", flush=True)

    header_write(row, out, score)
    print(f"file  | {HEADER_PATH.name}"
          f" | {HEADER_PATH.stat().st_size / 1000.0:.1f} kB", flush=True)


if __name__ == "__main__":
    main()
