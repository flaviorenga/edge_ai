# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import sys
import time
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import roc_auc_score
from torch import nn

from front_end import MEL_BANDS

CONTEXT = 5                 # Mel frames per input (DCASE baseline)
INPUT_SIZE = MEL_BANDS * CONTEXT
HIDDEN = 128
BOTTLENECK = 8
EPOCHS = 30
BATCH = 512
LEARNING_RATE = 1e-3
VAL_SHARE = 0.1             # train clips kept out for the val loss
MAX_FPR = 0.1               # pAUC range (DCASE)
SEED = 0
STD_FLOOR = 1e-3            # guard of the band std

SCRIPT_DIR = Path(__file__).resolve().parent
DCASE_DIR = SCRIPT_DIR / "data" / "dcase24"
AE_DIR = SCRIPT_DIR / "data" / "dcase_ae"


class AutoEncoder(nn.Module):

    def __init__(self) -> None:

        super().__init__()

        # NOTE: 4 x Dense 128 -> 8 -> 4 x Dense 128 -> 320, each hidden
        #       layer with BatchNorm + ReLU (folds into the Dense for int8)
        def block(
            size_in: int,
            size_out: int
        ) -> list:

            return [nn.Linear(size_in, size_out), nn.BatchNorm1d(size_out),
                    nn.ReLU()]

        sizes = [INPUT_SIZE] + [HIDDEN] * 4 + [BOTTLENECK] + [HIDDEN] * 4
        layers = []
        for size_in, size_out in zip(sizes[:-1], sizes[1:]):
            layers += block(size_in, size_out)
        layers.append(nn.Linear(HIDDEN, INPUT_SIZE))
        self.net = nn.Sequential(*layers)

    def forward(
        self,
        x: torch.Tensor
    ) -> torch.Tensor:

        return self.net(x)


def device_pick() -> torch.device:

    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def window_batch(
    images: torch.Tensor,
    clips: torch.Tensor,
    starts: torch.Tensor
) -> torch.Tensor:

    # NOTE: CONTEXT frames side by side, frame after frame
    #       -> row = [f0 b0..b63, f1 b0..b63, ...] = 320 numbers
    offsets = torch.arange(CONTEXT, device=images.device)
    frames = images[clips[:, None], :, starts[:, None] + offsets]
    return frames.reshape(len(clips), INPUT_SIZE)


def clip_scores(
    model: AutoEncoder,
    images: torch.Tensor
) -> np.ndarray:

    # NOTE: clip score = mean square error over every window of the clip
    model.eval()
    count = images.shape[2] - CONTEXT + 1
    starts = torch.arange(count, device=images.device)
    scores = []
    with torch.no_grad():
        for i in range(images.shape[0]):
            clips = torch.full_like(starts, i)
            rows = window_batch(images, clips, starts)
            error = ((model(rows) - rows) ** 2).mean()
            scores.append(float(error))
    return np.array(scores)


def dcase_metrics(
    scores: np.ndarray,
    domain: np.ndarray,
    label: np.ndarray
) -> tuple:

    # NOTE: AUC of domain d -> normal clips of d vs every anomalous clip;
    #       pAUC -> every clip, false positive rate up to MAX_FPR
    truth = (label == "anomaly").astype(int)
    result = []
    for side in ("source", "target"):
        mask = (label == "anomaly") | (domain == side)
        result.append(roc_auc_score(truth[mask], scores[mask]))
    result.append(roc_auc_score(truth, scores, max_fpr=MAX_FPR))
    return tuple(100.0 * value for value in result)


def main() -> None:

    # NOTE: python ae_train.py [machine, default fan]
    machine = sys.argv[1] if len(sys.argv) > 1 else "fan"
    torch.manual_seed(SEED)
    rng = np.random.default_rng(SEED)
    device = device_pick()
    data = np.load(DCASE_DIR / f"{machine}_logmel.npz")
    images = data["images"]
    split = data["split"]

    # NOTE: train clips -> fit / val split by whole clip, no time overlap
    train_idx = np.flatnonzero(split == "train")
    rng.shuffle(train_idx)
    val_count = int(round(VAL_SHARE * len(train_idx)))
    val_idx = np.sort(train_idx[:val_count])
    fit_idx = np.sort(train_idx[val_count:])
    test_idx = np.flatnonzero(split == "test")

    # NOTE: band mean and std of the fit clips -> C constants later
    band_mean = images[fit_idx].mean(axis=(0, 2))
    band_std = np.maximum(images[fit_idx].std(axis=(0, 2)), STD_FLOOR)
    scaled = (images - band_mean[None, :, None]) / band_std[None, :, None]
    fit = torch.tensor(scaled[fit_idx], device=device)
    val = torch.tensor(scaled[val_idx], device=device)
    test = torch.tensor(scaled[test_idx], device=device)

    model = AutoEncoder().to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)
    params = sum(p.numel() for p in model.parameters())
    count = fit.shape[2] - CONTEXT + 1
    steps = fit.shape[0] * count // BATCH
    print(f"data  | {machine} | fit {len(fit_idx)} | val {len(val_idx)}"
          f" | test {len(test_idx)} clips | device {device.type}",
          flush=True)
    print(f"model | params {params} | input {INPUT_SIZE}"
          f" | steps per epoch {steps}", flush=True)

    for epoch in range(1, EPOCHS + 1):
        # NOTE: one epoch = every window of the fit clips once, random order
        start = time.time()
        model.train()
        order = torch.randperm(fit.shape[0] * count, device=device)
        # NOTE: loss summed on the device -> no wait for the GPU each step
        total = torch.zeros((), device=device)
        for step in range(steps):
            pick = order[step * BATCH:(step + 1) * BATCH]
            rows = window_batch(fit, pick // count, pick % count)
            loss = ((model(rows) - rows) ** 2).mean()
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            total += loss.detach()
        val_loss = clip_scores(model, val).mean()
        print(f"epoch | {epoch:2d} / {EPOCHS} | fit {float(total) / steps:.4f}"
              f" | val {val_loss:.4f} | {time.time() - start:5.1f} s",
              flush=True)

    scores = clip_scores(model, test)
    auc_source, auc_target, pauc = dcase_metrics(
        scores, data["domain"][test_idx], data["label"][test_idx])
    print(f"test  | auc source {auc_source:5.2f} % | auc target"
          f" {auc_target:5.2f} % | pauc {pauc:5.2f} %", flush=True)

    # NOTE: weights in .pt, band constants and scores in .npz
    AE_DIR.mkdir(parents=True, exist_ok=True)
    weights_path = AE_DIR / f"ae_{machine}.pt"
    torch.save(model.state_dict(), weights_path)
    np.savez(AE_DIR / f"ae_{machine}_norm.npz", band_mean=band_mean,
             band_std=band_std, val_scores=clip_scores(model, val),
             test_scores=scores)
    print(f"file  | {weights_path.name}"
          f" | {weights_path.stat().st_size / 1e3:.0f} kB"
          f" | ae_{machine}_norm.npz", flush=True)


if __name__ == "__main__":
    main()
