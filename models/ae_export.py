# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import sys

import numpy as np
import onnx
import onnxruntime as ort
import torch
from onnx import TensorProto, helper, numpy_helper
from onnxruntime.quantization import (CalibrationDataReader, CalibrationMethod,
                                      QuantFormat, QuantType, quantize_static)
from torch import nn

from ae_train import CONTEXT, INPUT_SIZE, SEED, AutoEncoder, dcase_metrics
from paths import DCASE_AE_DIR, DCASE_FEATURES_DIR

OPSET = 13                  # ST Edge AI Core reads ONNX opset 7-13 safely
CALIB_ROWS = 2000           # windows for the int8 range of each tensor


def layers_fold(
    model: AutoEncoder
) -> list:

    # NOTE: Linear + BatchNorm -> one Linear with new weight and bias
    #       gain = g / sqrt(var + eps), w' = w * gain,
    #       b' = (b - mean) * gain + beta
    modules = list(model.net)
    layers = []
    i = 0
    while i < len(modules):
        linear = modules[i]
        weight = linear.weight.detach().double().numpy()
        bias = linear.bias.detach().double().numpy()
        norm = modules[i + 1] if i + 1 < len(modules) else None
        if isinstance(norm, nn.BatchNorm1d):
            gain = (norm.weight.detach().double().numpy()
                    / np.sqrt(norm.running_var.double().numpy() + norm.eps))
            weight = weight * gain[:, None]
            bias = ((bias - norm.running_mean.double().numpy()) * gain
                    + norm.bias.detach().double().numpy())
            layers.append((weight, bias, True))
            i += 3
        else:
            layers.append((weight, bias, False))
            i += 1
    return layers


def graph_build(
    layers: list
) -> onnx.ModelProto:

    # NOTE: chain of Gemm (+ Relu), batch fixed to 1 as on the board
    nodes = []
    weights = []
    name = "input"
    for k, (weight, bias, relu) in enumerate(layers):
        weights += [numpy_helper.from_array(weight.astype(np.float32),
                                            f"w{k}"),
                    numpy_helper.from_array(bias.astype(np.float32), f"b{k}")]
        out = f"gemm{k}"
        nodes.append(helper.make_node("Gemm", [name, f"w{k}", f"b{k}"], [out],
                                      transB=1))
        name = out
        if relu:
            out = f"relu{k}"
            nodes.append(helper.make_node("Relu", [name], [out]))
            name = out
    nodes[-1].output[0] = "output"
    graph = helper.make_graph(
        nodes, "ae_fan",
        [helper.make_tensor_value_info("input", TensorProto.FLOAT,
                                       [1, INPUT_SIZE])],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT,
                                       [1, INPUT_SIZE])],
        weights)
    model = helper.make_model(graph,
                              opset_imports=[helper.make_opsetid("", OPSET)])
    model.ir_version = 8
    onnx.checker.check_model(model)
    return model


def clip_windows(
    image: np.ndarray
) -> np.ndarray:

    # NOTE: every CONTEXT frame window of one clip, same order as in training
    count = image.shape[1] - CONTEXT + 1
    rows = np.stack([image[:, t:t + CONTEXT].T.reshape(-1)
                     for t in range(count)])
    return rows.astype(np.float32)


class WindowReader(CalibrationDataReader):

    def __init__(
        self,
        rows: np.ndarray
    ) -> None:

        self.rows = iter(rows)

    def get_next(self) -> dict:

        row = next(self.rows, None)
        return None if row is None else {"input": row[None, :]}


def session_scores(
    session: ort.InferenceSession,
    images: np.ndarray
) -> np.ndarray:

    # NOTE: clip score = mean square error over every window, one at a time
    scores = []
    for image in images:
        rows = clip_windows(image)
        errors = [np.mean((session.run(None, {"input": row[None, :]})[0]
                           - row) ** 2) for row in rows]
        scores.append(float(np.mean(errors)))
    return np.array(scores)


def main() -> None:

    # NOTE: python ae_export.py [machine, default fan]
    machine = sys.argv[1] if len(sys.argv) > 1 else "fan"
    rng = np.random.default_rng(SEED)
    model = AutoEncoder()
    model.load_state_dict(torch.load(DCASE_AE_DIR / f"ae_{machine}.pt"))
    model.eval()
    norm = np.load(DCASE_AE_DIR / f"ae_{machine}_norm.npz")
    data = np.load(DCASE_FEATURES_DIR / f"{machine}_logmel.npz")
    scaled = ((data["images"] - norm["band_mean"][None, :, None])
              / norm["band_std"][None, :, None])
    split = data["split"]

    # NOTE: float ONNX, then check it against PyTorch on random windows
    float_path = DCASE_AE_DIR / f"ae_{machine}_float.onnx"
    onnx.save(graph_build(layers_fold(model)), float_path)
    train = scaled[split == "train"]
    picks = rng.integers(0, len(train), CALIB_ROWS)
    starts = rng.integers(0, train.shape[2] - CONTEXT + 1, CALIB_ROWS)
    rows = np.stack([train[c, :, s:s + CONTEXT].T.reshape(-1)
                     for c, s in zip(picks, starts)]).astype(np.float32)
    session = ort.InferenceSession(str(float_path))
    with torch.no_grad():
        ref = model(torch.tensor(rows)).numpy()
    out = np.concatenate([session.run(None, {"input": row[None, :]})[0]
                          for row in rows])
    print(f"fold  | {float_path.name} | opset {OPSET}"
          f" | max diff vs torch {np.abs(out - ref).max():.1e}", flush=True)

    # NOTE: int8 QDQ as ST suggests -> per channel symmetric int8
    #       weights, asymmetric int8 activations, MinMax ranges
    int8_path = DCASE_AE_DIR / f"ae_{machine}_int8.onnx"
    quantize_static(str(float_path), str(int8_path), WindowReader(rows),
                    quant_format=QuantFormat.QDQ, per_channel=True,
                    weight_type=QuantType.QInt8,
                    activation_type=QuantType.QInt8,
                    calibrate_method=CalibrationMethod.MinMax)
    opset = onnx.load(int8_path).opset_import[0].version
    print(f"quant | {int8_path.name} | opset {opset}"
          f" | {int8_path.stat().st_size / 1e3:.0f} kB", flush=True)

    # NOTE: DCASE metrics on the test clips, float vs int8
    test = scaled[split == "test"]
    domain = data["domain"][split == "test"]
    label = data["label"][split == "test"]
    scores = {}
    for kind, path in (("float", float_path), ("int8", int8_path)):
        scores[kind] = session_scores(ort.InferenceSession(str(path)), test)
        auc_source, auc_target, pauc = dcase_metrics(scores[kind], domain,
                                                     label)
        print(f"score | {kind:5s} | auc source {auc_source:5.2f} %"
              f" | auc target {auc_target:5.2f} % | pauc {pauc:5.2f} %",
              flush=True)
    shift = np.abs(scores["int8"] / scores["float"] - 1.0)
    print(f"shift | clip score int8 vs float"
          f" | median {100.0 * np.median(shift):.3f} %"
          f" | max {100.0 * shift.max():.3f} %", flush=True)


if __name__ == "__main__":
    main()
