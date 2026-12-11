# Data · STWIN.box Edge AI


> **NOTE:** *the data stay on the Mac, out of git. Git keeps only this file, `MANIFEST.sha256` and the two files of the model on the board: `artifacts/fcae_bench_fan/bench_ae_int8.onnx` and `bench_ae_norm.npz`. Every path of the scripts comes from `models/paths.py`; the variable `STWINBOX_DATA_DIR` moves the root of this folder (e.g. to a temp copy for checks).*


| Folder | Content | From → To | Size |
| :--- | :--- | :--- | :--- |
| `raw/bench_fan/` | Fan bench, WAV 25 kHz of S12. `pilot/`: 11 short sessions of Phase 1 and the 4 figures of `bench_check.py`, `bench_tape.py`. S1–S4: 18 sessions of Phase 2 (S1–S3 Site A, S4 Site B), each with `audio.wav`, `packets.bin`, `meta.json`, `note.txt`. `setup_log.txt`: notes on the bench | `s12_recorder.py` → `bench_check.py`, `bench_tape.py`, `bench_session.py`, `bench_features.py` | 1.0 GB |
| `raw/dcase_2024/fan/` | DCASE 2024 Task 2 dev, fan: 1000 train and 200 test clips (16 kHz), `attributes_00.csv` | Zenodo 10902294 → `dcase_features.py` | 370 MB |
| `features/bench_fan/` | 18 log-Mel files `<session>_<kind>.npz` (`mel` 64 × T, `keep`) | `bench_features.py` → `bench_folds.py`, `bench_final.py`, `ae_vector.py` | 460 MB |
| `features/dcase_2024/` | `fan_logmel.npz` | `dcase_features.py` → `ae_train.py`, `ae_export.py`, `ae_vector.py` | 286 MB |
| `artifacts/fcae_bench_fan/` | FC-AE of the board: `bench_ae.pt`, `bench_ae_float.onnx`, `bench_ae_int8.onnx`, `bench_ae_norm.npz`, `bench_ae_val.npz`, 2 logs; ST Edge AI Core v4.1.0 output in `st_gen/`, `st_val/`, `st_ws/` | `bench_final.py`, `stedgeai` → `ae_vector.py`, S13 | 12 MB |
| `artifacts/fcae_dcase_2024_fan/` | FC-AE of DCASE (Phase 2 baseline): `ae_fan.pt`, ONNX float and int8, `ae_fan_norm.npz`, `ae_fan_val.npz`, logs of `stedgeai`; output in `st_gen/`, `st_out/`, `st_val/`, `st_ws/` | `ae_train.py`, `ae_export.py`, `stedgeai` → `ae_vector.py dcase` | 19 MB |
| `logs/s13/` | Board logs `mon_*.txt` of S13 (one is the live S5 session) and the S5 notes | `s13_monitor.py` → `s13_live.py` | 0.7 MB |
| `external/yamnet_256/` | YAMNet-256 int8 of the ST model zoo (tag v4.1.0) and its ST Edge AI analysis in `out/`, `ws/`: reference of Phase 0 | ST model zoo → none | 0.9 MB |


### Rules


1. `raw/` holds the original sessions: never edit, never delete.
2. `features/` and `artifacts/` come from the scripts and can be rebuilt; the frozen baseline of Phase 2 stays as it is.
3. DCASE (CC BY-NC-SA 4.0) and YAMNet come from their sources: never in git; on a new Mac, download them again.
4. After each change of the data, update the manifest and commit it.


### Check


```bash
cd "$HOME/Gemmate/gemmate-stwinbox/data"
shasum -a 256 -c --quiet MANIFEST.sha256 && echo "MANIFEST OK"
```


### Manifest Update


```bash
cd "$HOME/Gemmate/gemmate-stwinbox/data"
find . -type f ! -name .DS_Store ! -path ./README.md ! -path ./MANIFEST.sha256 -print0 \
  | LC_ALL=C sort -z | xargs -0 shasum -a 256 | sed 's|  \./|  |' > MANIFEST.sha256
```
