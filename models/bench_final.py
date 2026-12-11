# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import numpy as np
import onnx
import onnxruntime as ort
import torch
from onnxruntime.quantization import (CalibrationMethod, QuantFormat,
                                      QuantType, quantize_static)

from ae_export import CALIB_ROWS, WindowReader, graph_build, layers_fold
from ae_train import CONTEXT, SEED
from bench_folds import (ALARM_PCT, SEC_WINDOWS, model_train, record_load,
                         record_seconds, window_valid)
from paths import BENCH_AE_DIR

SESSIONS = ("s1", "s2", "s3", "s4")
CHECK_SECONDS = 200         # clean train seconds for the int8 check
VAL_ROWS = 50               # windows per kind in the validate file
VAL_KINDS = ("normal", "intake", "medium", "tape")


def onnx_scores(
    session: ort.InferenceSession,
    rows: np.ndarray
) -> np.ndarray:

    # NOTE: batch fixed to 1 in the graph -> one window at a time
    out = np.concatenate([session.run(None, {"input": row[None, :]})[0]
                          for row in rows])
    return np.mean((out.astype(np.float64) - rows) ** 2, axis=1)


def main() -> None:

    rng = np.random.default_rng(SEED)

    # NOTE: final model -> every Site A session plus the Site B one
    loaded = [record_load(s, "normal") for s in SESSIONS]
    clean = np.concatenate([f[k] for f, k in loaded])
    mean = clean.mean(axis=0)
    std = clean.std(axis=0)
    scaled, starts, offset = [], [], 0
    for f, k in loaded:
        scaled.append((f - mean) / std)
        starts.append(np.flatnonzero(window_valid(k)) + offset)
        offset += len(f)
    scaled = np.concatenate(scaled).astype(np.float32)
    starts = np.concatenate(starts)
    print(f"data  | final | train {' '.join(SESSIONS)}"
          f" | windows {len(starts)}", flush=True)
    model = model_train(torch.from_numpy(scaled), torch.from_numpy(starts))

    # NOTE: threshold = ALARM_PCT of the clean train seconds (float)
    seen = [record_seconds(model, s, "normal", mean, std) for s in SESSIONS]
    seconds = np.concatenate([sec[c] for sec, c, _ in seen])
    thresh = float(np.percentile(seconds, ALARM_PCT))
    print(f"thr   | final | {ALARM_PCT:.0f}th pct of {len(seconds)} train"
          f" seconds | {thresh:.4f}", flush=True)
    BENCH_AE_DIR.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), BENCH_AE_DIR / "bench_ae.pt")
    np.savez(BENCH_AE_DIR / "bench_ae_norm.npz", band_mean=mean, band_std=std,
             threshold=thresh)

    # NOTE: float ONNX, then int8 QDQ calibrated on board windows
    float_path = BENCH_AE_DIR / "bench_ae_float.onnx"
    int8_path = BENCH_AE_DIR / "bench_ae_int8.onnx"
    onnx.save(graph_build(layers_fold(model)), float_path)
    picks = rng.choice(starts, CALIB_ROWS, replace=False)
    rows = np.stack([scaled[p:p + CONTEXT].reshape(-1) for p in picks])
    quantize_static(str(float_path), str(int8_path), WindowReader(rows),
                    quant_format=QuantFormat.QDQ, per_channel=True,
                    weight_type=QuantType.QInt8,
                    activation_type=QuantType.QInt8,
                    calibrate_method=CalibrationMethod.MinMax)
    with torch.no_grad():
        ref = model(torch.from_numpy(rows)).numpy()
    f_sess = ort.InferenceSession(str(float_path))
    out = np.concatenate([f_sess.run(None, {"input": r[None, :]})[0]
                          for r in rows])
    print(f"onnx  | {float_path.name} | max diff vs torch"
          f" {np.abs(out - ref).max():.1e} | {int8_path.name}"
          f" {int8_path.stat().st_size / 1e3:.0f} kB", flush=True)

    # NOTE: int8 vs float on CHECK_SECONDS random clean train seconds
    #       -> second score shift and threshold ratio
    q_sess = ort.InferenceSession(str(int8_path))
    valid = np.zeros(len(scaled), dtype=bool)
    valid[starts] = True
    sec_starts = [first + np.arange(SEC_WINDOWS)
                  for first in starts[::SEC_WINDOWS]
                  if valid[first:first + SEC_WINDOWS].all()]
    pick = rng.choice(len(sec_starts), CHECK_SECONDS, replace=False)
    f_sec, q_sec = [], []
    for i in pick:
        block = np.stack([scaled[p:p + CONTEXT].reshape(-1)
                          for p in sec_starts[i]])
        f_sec.append(onnx_scores(f_sess, block).mean())
        q_sec.append(onnx_scores(q_sess, block).mean())
    f_sec, q_sec = np.array(f_sec), np.array(q_sec)
    shift = np.abs(q_sec / f_sec - 1.0)
    ratio = (np.percentile(q_sec, ALARM_PCT)
             / np.percentile(f_sec, ALARM_PCT))
    print(f"int8  | {CHECK_SECONDS} seconds | shift median"
          f" {100.0 * np.median(shift):.2f} % | max"
          f" {100.0 * shift.max():.2f} % | {ALARM_PCT:.0f}th pct ratio"
          f" {ratio:.4f}", flush=True)

    # NOTE: validate file -> VAL_ROWS windows of each kind of s4
    val = []
    for kind in VAL_KINDS:
        frames, keep = record_load("s4", kind)
        good = np.flatnonzero(window_valid(keep))
        for p in rng.choice(good, VAL_ROWS, replace=False):
            val.append(((frames[p:p + CONTEXT] - mean) / std).reshape(-1))
    val = np.stack(val).astype(np.float32)
    np.savez(BENCH_AE_DIR / "bench_ae_val.npz", m_inputs_1=val)
    print(f"val   | bench_ae_val.npz | {val.shape} | in {val.min():+.2f}"
          f" .. {val.max():+.2f}", flush=True)


if __name__ == "__main__":
    main()
