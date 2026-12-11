# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import numpy as np
import torch
from sklearn.metrics import roc_auc_score

from ae_train import CONTEXT, SEED, AutoEncoder
from bench_features import SKIP_SEC
from front_end import FS_OUT_HZ, HOP
from paths import BENCH_AE_DIR, BENCH_FEATURES_DIR

EPOCHS = 30
BATCH = 512
LEARN_RATE = 1e-3
SEC_WINDOWS = 98            # windows per decision (~1 s, as on the board)
ALARM_PCT = 99.0            # threshold = percentile of normal seconds
CALIB_SEC = 600.0           # [s] head of s4_normal for the new threshold
ANOMALIES = ("intake", "medium", "tape", "background")

# NOTE: folds -> (name, train sessions, test session)
FOLDS = (("A", ("s1", "s3"), "s2"),
         ("B", ("s1", "s2"), "s3"),
         ("C", ("s1", "s2", "s3"), "s4"))


def record_load(
    session: str,
    kind: str
) -> tuple:

    # NOTE: frames (T, 64) and keep mask (T,) of one recording, or None
    path = BENCH_FEATURES_DIR / f"{session}_{kind}.npz"
    if not path.exists():
        return None
    data = np.load(path)
    return data["mel"].T.astype(np.float32), data["keep"]


def window_valid(
    keep: np.ndarray
) -> np.ndarray:

    # NOTE: window t = frames t .. t + CONTEXT - 1 -> valid if all kept
    view = np.lib.stride_tricks.sliding_window_view(keep, CONTEXT)
    return view.all(axis=1)


def window_batch(
    frames: torch.Tensor,
    starts: torch.Tensor
) -> torch.Tensor:

    # NOTE: frame after frame -> [f0 b0..b63, f1 b0..b63, ...] as on board
    index = starts[:, None] + torch.arange(CONTEXT)[None, :]
    return frames[index].reshape(len(starts), -1)


def model_train(
    frames: torch.Tensor,
    starts: torch.Tensor
) -> AutoEncoder:

    # NOTE: plain MSE autoencoder on every valid window, fixed epochs
    torch.manual_seed(SEED)
    model = AutoEncoder()
    optim = torch.optim.Adam(model.parameters(), lr=LEARN_RATE)
    for epoch in range(1, EPOCHS + 1):
        model.train()
        order = starts[torch.randperm(len(starts))]
        total = 0.0
        for first in range(0, len(order), BATCH):
            rows = window_batch(frames, order[first:first + BATCH])
            if len(rows) < 2:
                continue
            loss = torch.mean((model(rows) - rows) ** 2)
            optim.zero_grad()
            loss.backward()
            optim.step()
            total += loss.item() * len(rows)
        if epoch % 5 == 0 or epoch == 1:
            print(f"train | epoch {epoch:2d} | loss {total / len(order):.4f}",
                  flush=True)
    model.eval()
    return model


def window_scores(
    model: AutoEncoder,
    frames: np.ndarray
) -> np.ndarray:

    # NOTE: mean square error of every window of one recording
    tensor = torch.from_numpy(frames)
    count = len(frames) - CONTEXT + 1
    scores = np.zeros(count, dtype=np.float32)
    with torch.no_grad():
        for first in range(0, count, 8192):
            starts = torch.arange(first, min(first + 8192, count))
            rows = window_batch(tensor, starts)
            scores[first:first + len(starts)] = (
                torch.mean((model(rows) - rows) ** 2, dim=1).numpy())
    return scores


def second_scores(
    scores: np.ndarray,
    valid: np.ndarray
) -> tuple:

    # NOTE: SEC_WINDOWS windows -> one decision, as the board does
    #       clean: every window of the second is valid
    #       start: second after the head cut (notes ignored)
    count = len(scores) // SEC_WINDOWS
    sec = scores[:count * SEC_WINDOWS].reshape(count, -1).mean(axis=1)
    clean = valid[:count * SEC_WINDOWS].reshape(count, -1).all(axis=1)
    head = np.arange(count) * SEC_WINDOWS * HOP / FS_OUT_HZ >= SKIP_SEC
    return sec, clean, head


def record_seconds(
    model: AutoEncoder,
    session: str,
    kind: str,
    mean: np.ndarray,
    std: np.ndarray
) -> tuple:

    # NOTE: one recording -> (second scores, clean mask, head mask)
    loaded = record_load(session, kind)
    if loaded is None:
        return None
    frames, keep = loaded
    scores = window_scores(model, (frames - mean) / std)
    return second_scores(scores, window_valid(keep))


def test_print(
    name: str,
    found: dict,
    thresh: float,
    normal: np.ndarray
) -> None:

    # NOTE: alarm rate and AUC of each anomaly vs the clean test normal
    for kind in ANOMALIES:
        if kind not in found:
            continue
        sec, clean, _ = found[kind]
        part = sec[clean]
        auc = roc_auc_score(np.r_[np.zeros(len(normal)), np.ones(len(part))],
                            np.r_[normal, part])
        print(f"test  | {name} {kind:10s} | seconds {len(part):4d}"
              f" | detect {100.0 * np.mean(part > thresh):5.1f} %"
              f" | auc {auc:.3f}", flush=True)


def main() -> None:

    for fold, train, test in FOLDS:

        # NOTE: band scale from the clean training frames only
        loaded = [record_load(s, "normal") for s in train]
        clean = np.concatenate([f[k] for f, k in loaded])
        mean = clean.mean(axis=0)
        std = clean.std(axis=0)
        frames, starts, offset = [], [], 0
        for f, k in loaded:
            frames.append((f - mean) / std)
            starts.append(np.flatnonzero(window_valid(k)) + offset)
            offset += len(f)
        frames = torch.from_numpy(np.concatenate(frames))
        starts = torch.from_numpy(np.concatenate(starts))
        print(f"data  | fold {fold} | train {' '.join(train)} | test {test}"
              f" | windows {len(starts)}", flush=True)
        model = model_train(frames, starts)

        # NOTE: threshold = ALARM_PCT of the clean training seconds
        seen = [record_seconds(model, s, "normal", mean, std) for s in train]
        thresh = float(np.percentile(np.concatenate(
            [sec[clean] for sec, clean, _ in seen]), ALARM_PCT))
        print(f"thr   | fold {fold} | {ALARM_PCT:.0f}th pct of train seconds"
              f" | {thresh:.4f}", flush=True)

        # NOTE: test session -> false alarms per hour, then anomalies
        found = {kind: record_seconds(model, test, kind, mean, std)
                 for kind in ("normal",) + ANOMALIES}
        found = {k: v for k, v in found.items() if v is not None}
        sec, clean, head = found["normal"]
        for label, mask in (("clean", clean), ("all", head)):
            print(f"test  | {test} normal {label:5s} | seconds {mask.sum():4d}"
                  f" | alarm/h {3600.0 * np.mean(sec[mask] > thresh):6.1f}",
                  flush=True)
        test_print(test, found, thresh, sec[clean])

        if fold == "C":
            # NOTE: new room -> threshold from the head of s4_normal,
            #       test on the rest of the session
            time = np.arange(len(sec)) * SEC_WINDOWS * HOP / FS_OUT_HZ
            calib = clean & (time < CALIB_SEC)
            later = clean & (time >= CALIB_SEC)
            local = float(np.percentile(sec[calib], ALARM_PCT))
            print(f"thr   | fold C | {ALARM_PCT:.0f}th pct of s4 first"
                  f" {CALIB_SEC:.0f} s | {local:.4f}", flush=True)
            print(f"test  | s4 normal later | seconds {later.sum():4d}"
                  f" | alarm/h {3600.0 * np.mean(sec[later] > local):6.1f}",
                  flush=True)
            test_print("s4", found, local, sec[later])
            BENCH_AE_DIR.mkdir(parents=True, exist_ok=True)
            torch.save(model.state_dict(),
                       BENCH_AE_DIR / "bench_fold_c.pt")
            np.savez(BENCH_AE_DIR / "bench_fold_c_norm.npz",
                     band_mean=mean, band_std=std, threshold=thresh,
                     threshold_s4=local)


if __name__ == "__main__":
    main()
