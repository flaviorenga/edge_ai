<p align="center">
  <img src="docs/assets/logo_gemmate_technologies.svg" alt="Gemmate Technologies" width="180">
</p>

<h1 align="center">Gemmate Technologies · AIoT R&D</h1>

<p align="center">
  <i>Ogni nostra cognizione prencipia da' sentimenti</i><br>
  <b>Leonardo da Vinci</b>
</p>

---

## STWIN.box Acoustic Node — S06 / S07

**S06** measures **how much** sound reaches the microphone (RMS over time), while **S07** measures **at which frequencies** (FFT).

Same acquisition, two analyses, each with a Python monitor that plots in real time and saves CSV files.

<p align="center">
  <img src="docs/assets/s07_figure_example.png" alt="S07 Spectrum Monitor screenshot" width="100%">
</p>
<p align="center">
  <sub><b>Fig. 1 - S07 Spectrum Monitor.</b> Screenshot of the S07 monitor while a music track plays, with hand claps in time in the background. <b>a</b>, Band RMS over time (Low, Mid, Ultra). <b>b</b>, Spectrum from 0 to 80 kHz: black, current 40.96 ms window; sky blue, max hold.</sub>
</p>

### 1. Setup

#### 1.1 Software

| Tool | Version |
|---|---|
| VS Code + **STM32CubeIDE for Visual Studio Code** extension | `latest` |
| STM32CubeProgrammer | `2.23.0` |
| STM32CubeMX | `6.18.1 + FW_U5 V1.9.0` |
| Python (conda or system) | `≥ 3.10` |

> **NOTE**: CMake and Ninja come with the ST extension (in `~/Library/Application Support/stm32cube/bundles`), so there is no extra install, while STM32CubeMX is only for the `.ioc` files.

#### 1.2 Environment

```bash
# git (Xcode Command Line Tools)
xcode-select --install

# Miniconda for Apple Silicon, in ~/Conda
curl -L -o "$HOME/miniconda-installer.sh" https://repo.anaconda.com/miniconda/Miniconda3-latest-MacOSX-arm64.sh
bash "$HOME/miniconda-installer.sh" -b -p "$HOME/Conda"
rm "$HOME/miniconda-installer.sh"
source "$HOME/Conda/bin/activate"
conda init zsh
exec zsh
conda config --set auto_activate false

# repository and Python environment
git clone https://github.com/glfnc/gemmate-stwinbox.git ~/Gemmate/gemmate-stwinbox
cd ~/Gemmate/gemmate-stwinbox
conda env create -f tools/environment.yml
conda activate gemmate

# without conda, alternatively:
# python3 -m venv .venv && source .venv/bin/activate && pip install -r tools/requirements.txt
```

> **NOTE**: to use `code .` from the terminal, open VS Code once, then **⇧⌘P → Shell Command: Install 'code' command in PATH**.

#### 1.3 Hardware

- board out of the case, on a cloth, with the microphone hole **M1 (top side)** free;
- STLINK-V3MINIE probe on connector **CN4** (flat cable), probe USB-C to the Mac;
- board USB-C for power.

#### 1.4 First build

```bash
cd ~/Gemmate/gemmate-stwinbox/firmware/s07_ADC_mic_DMA_FFT     # or s06_ADC_mic_timer_DMA
code .
```

> **NOTE**: in VS Code, pop-up **Yes** → preset **Debug** → **⇧⌘P → CMake: Configure** → **CMake: Build**.

### 2. Quick Start

```bash
conda activate gemmate
R="$HOME/Gemmate/gemmate-stwinbox"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
fl() { STM32_Programmer_CLI -c port=SWD mode=UR -w "$R"/firmware/s$1_*/build/Debug/s$1_*.elf -v -rst; }

# S06
"$NINJA" -C "$R/firmware/s06_ADC_mic_timer_DMA/build/Debug" && fl 06
python "$R/tools/s06_python_monitor/s06_python_monitor.py"

# S07
"$NINJA" -C "$R/firmware/s07_ADC_mic_DMA_FFT/build/Debug" && fl 07
python "$R/tools/s07_python_monitor/s07_python_monitor.py"
```

- **Press** `r` to reset the Max Hold (S07), or `e` to export the figure (PDF + PNG).
- **RESET** on the board: the plots restart from zero, and S06 recalibrates the floor, so keep **3 s of silence**.
- **Data** goes to `tools/s0X_python_monitor/data/` and stays out of GitHub.

### 3. Pipeline

```
Air ─► IMP23ABSU + TSV912 op-amp (2.75 V from LDO, PE15)
    ─► ADC1 14-bit (PC1) on each TIM6 trigger at 200 kHz (HSE 16 MHz crystal → 128 MHz)
    ─► Circular GPDMA: 2 × 2048 samples → 1 block = 10.24 ms
    ├─► S06: DC removal (mean subtraction) → RMS → threshold with hysteresis → report every 2 blocks (20.48 ms)
    └─► S07: DC removal (mean subtraction) → Hann window → 2048-point FFT → 3 bands + 205 bars → report every 4 blocks (40.96 ms)
```

### 4. Parameters

The **Variable** column shows where each value is set: `USER_…` in `main.c`, UPPER_CASE names in the Python monitors, CubeMX for the `.ioc`. Values that appear in both firmware and monitor must match in **both** files.

| Parameter | Value | Source | Variable |
|---|---|---|---|
| SYSCLK | 128 MHz | HSE 16 MHz × 8 | CubeMX: PLLM 1, PLLN 8, PLLR 1 |
| Sample rate (fₛ) | 200 000 Hz | 128 MHz / 640 (TIM6: PSC 0, ARR 639) | CubeMX: TIM6 PSC, ARR · `USER_SAMPLE_RATE_HZ` · `SAMPLE_RATE_HZ` |
| Nyquist | 100 kHz | fₛ / 2 | — |
| ADC | 14-bit, 0 to 16383 | 2.75 V / 16384 = 167.8 µV per code | `USER_ADC_MAX_CODE` |
| Silence | ≈ 8192 in theory, ≈ 8267 on the board | mid-scale; the difference is the op-amp offset | — |
| Max RMS of a sine | 5792.6 codes | 8192 / √2 | — |
| Block | 2048 samples = 10.24 ms | DMA buffer 4096 = 2 halves | `USER_BLOCK_SAMPLES`, `USER_BUFFER_SAMPLES` · `BLOCK_SAMPLES` |
| CPU budget per block | 1 310 720 cycles | 10.24 ms × 128 MHz | — |
| S06 · report | 2 blocks = 20.48 ms | | `USER_REPORT_BLOCKS` (both files) |
| S06 · calibration | 293 blocks ≈ 3 s, ignore the first 49 (≈ 0.5 s) | initial stabilization | `USER_CALIB_BLOCKS`, `USER_WARMUP_BLOCKS` |
| S06 · thresholds | ON: 2.0 × floor (+6 dB) / OFF: 1.5 × floor (+3.5 dB) | hysteresis | `USER_THR_ON_FACTOR`, `USER_THR_OFF_FACTOR` |
| S07 · report | 4 blocks = 40.96 ms | | `USER_REPORT_BLOCKS` (both files) |
| S07 · FFT bin | Δf = 97.656 Hz | fₛ / 2048 | `USER_BIN_HZ` · `BIN_HZ` |
| S07 · Hann window | mean power 0.375 | noise power gain, mean of w² = 3/8 | `USER_HANN_POWER` |
| S07 · bands | LOW bins 1–40 (0.1–3.9 kHz) · MID 41–204 (4.0–19.9 kHz) · ULTRA 205–819 (20.0–80.0 kHz) | bin k = k × Δf | `USER_LOW_LAST_BIN`, `USER_MID_LAST_BIN`, `USER_ULTRA_LAST_BIN` · `LOW_LAST_BIN`… |
| S07 · bars | 205 × 390.6 Hz (4 bins) | bar j = bins 4j to 4j + 3; bar 0 = bins 1–3 (no bin 0: it is the mean) | `USER_BINS_PER_BAR`, `USER_SPEC_BARS` · `BINS_PER_BAR`, `SPEC_BARS` |
| S07 · bar level | −40 to +87.5 dB, 0.5 dB step | 1 byte per bar: code = 2 × (dB + 40) | `level_db` in `main.c` · `LEVEL_MIN_DB`, `LEVEL_MAX_DB` |
| S07 · spectrum stream | on | `0` stops the `SPEC` line | `USER_SPECTRUM_STREAM` |
| Serial link | 921 600 baud | 10.85 µs per character (10 bits) | CubeMX: USART2 Baud Rate · `BAUD_RATE` |
| Print time | S06 0.8 ms every 20.48 ms · S07 5.6 ms every 40.96 ms | at 115 200 baud S07 would take ≈ 45 ms, longer than its 40.96 ms window | — |

**Time axis:** every line carries `blk`, the block number since start-up. The monitor computes `t = blk × 10.24 ms`, i.e. the board's crystal time, which stays exact even when blocks are lost. Each point represents the window that **ends** at that instant.

### 5. Visualization — S06

> **NOTE**: this is the **envelope** (the "loudness" every 20.48 ms), **not** the waveform.

| Curve | Definition |
|---|---|
| **RMS Peak per Window** (vermillion) | RMS of the louder of the 2 blocks |
| **RMS Energy per Window** (blue) | energy mean of the 2 blocks; lower than the peak for short bursts |
| Noise Floor (black) | baseline noise at start-up |
| Threshold ON (purple) / OFF (orange) | start and end of an event; orange LED on throughout the event |

### 6. Visualization — S07

Each block gets its own FFT; the monitor shows the mean energy of 4 blocks (Bartlett's method), with a resolution of 97.66 Hz.

- **Panel a — bands over time:** RMS of Low (blue), Mid (green) and Ultra (vermillion) in ADC codes, log scale. Low² + Mid² + Ultra² ≈ S06 RMS² (minus the small 80–100 kHz part).
- **Panel b — 0–80 kHz spectrum:** level of each bar in **dB re 1 code** (0 dB = 1, +20 = 10, +40 = 100, +60 = 1000). Black is the current window, sky blue the maximum (Max Hold). Vertical lines mark the band boundaries.
- **Reference example:** a 1 kHz tone with RMS 100 gives Low = 100 and one bar at +40 dB. A tone across two bars splits between them (each up to −3 dB), while the band value stays exact.

### 7. Serial Output Fields

| Field | Definition | OK |
|---|---|---|
| `lost` | blocks never read | 0 |
| `late` | blocks read too late: the DMA already writes over them | 0 |
| `clip` | samples at 0 or 16383 (saturation) | 0 |
| `events` (S06) | events since start-up | — |
| `peak` (S07) | strongest frequency of the last block, in 97.66 Hz steps | — |
| `U/L` (S07) | 20·log10(Ultra / Low): negative = low frequencies, positive = ultrasound | — |
| `blk` | block number, basis of the time axis | grows |

| When you see… | It means… |
|---|---|
| Only Low high, U/L negative | voice, hum |
| Every band up at once, for an instant | a hit (clap, knock) |
| Ultra high, U/L positive | hiss, air leak, keys |
| `clip` > 0 | too close or too loud: S07 shows **fake frequencies**, move the source away |
| `lost` or `late` > 0 | the board cannot keep up: that data is **not** valid |
| Floor very different from usual | the environment is different: press RESET |

---
