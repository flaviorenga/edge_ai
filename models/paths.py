# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================

import os
from pathlib import Path

# NOTE: every path of the repo in one place -> scripts import from here;
#       STWINBOX_DATA_DIR moves the data root (e.g. a temp copy for checks),
#       default -> <repo>/data
ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("STWINBOX_DATA_DIR", ROOT_DIR / "data"))

RAW_DIR = DATA_DIR / "raw"
FEATURES_DIR = DATA_DIR / "features"
ARTIFACTS_DIR = DATA_DIR / "artifacts"
LOGS_DIR = DATA_DIR / "logs"

# NOTE: bench fan -> WAV of s12, log-Mel images, FC-AE of the board
BENCH_RAW_DIR = RAW_DIR / "bench_fan"
BENCH_PILOT_DIR = BENCH_RAW_DIR / "pilot"
BENCH_FEATURES_DIR = FEATURES_DIR / "bench_fan"
BENCH_AE_DIR = ARTIFACTS_DIR / "fcae_bench_fan"

# NOTE: DCASE 2024 Task 2 dev -> clips per machine, log-Mel, FC-AE (fan)
DCASE_RAW_DIR = RAW_DIR / "dcase_2024"
DCASE_FEATURES_DIR = FEATURES_DIR / "dcase_2024"
DCASE_AE_DIR = ARTIFACTS_DIR / "fcae_dcase_2024_fan"

# NOTE: board logs of s13_monitor.py
S13_LOG_DIR = LOGS_DIR / "s13"

# NOTE: firmware folders for the C headers of front_end.py, ae_vector.py
FIRMWARE_DIR = ROOT_DIR / "firmware"
COMMON_DIR = FIRMWARE_DIR / "common"
S13_INC_DIR = FIRMWARE_DIR / "s13_ADC_mic_DMA_FIR_AE" / "Core" / "Inc"
