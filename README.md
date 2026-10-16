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

Same acquisition, two analyses, with a Python monitor that plots in real time and saves CSV files.


### 1. Setup


#### 1.1 Software

| Tool | Version |
|---|---|
| VS Code + **STM32CubeIDE for Visual Studio Code** extension | `latest` |
| STM32CubeProgrammer | `2.23.0` |
| STM32CubeMX | `6.18.1 + FW_U5 V1.9.0` |
| Python (conda or system) | `≥ 3.10` |


#### 1.2 Python


```bash
cd ~/Gemmate/gemmate-stwinbox

conda env create -f tools/environment.yml # with conda
conda activate gemmate

# without conda, alternatively:
# python3 -m venv .venv && source .venv/bin/activate && pip install -r tools/requirements.txt
```

#### 1.3 Hardware
- board out of the case, on a cloth, microphone hole **M1 (top side)**;
- STLINK-V3MINIE probe on connector **CN4** (flat cable), probe USB-C to the Mac;
- board USB-C for power.

#### 1.4 Build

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
- **RESET** on the board: the plots restart from zero → S06 recalibrates the floor, so keep **3 s of silence**.
- **Data** goes to `tools/s0X_python_monitor/data/` and stays out of GitHub.

### 3. Pipeline

```
Air ─► IMP23ABSU + TSV912 op-amp (2.75 V from LDO, PE15)
    ─► ADC1 14-bit (PC1) on each TIM6 trigger at 200 kHz (HSE 16 MHz crystal → 128 MHz)
    ─► Circular GPDMA: 2 x 2048 samples → 1 block = 10.24 ms
    ├─► S06: DC removal (mean subtraction) → RMS → threshold with hysteresis → report every 2 blocks (20.48 ms)
    └─► S07: DC removal (mean subtraction) → Hann window → 2048-point FFT → 3 bands + 205 bars → report every 4 blocks (40.96 ms)
```

### 4. Parameters

| Parameter | Value | Source |
|---|---|---|
| SYSCLK | 128 MHz | HSE 16 MHz × 8 |
| Sample rate (fₛ) | 200 000 Hz | 128 MHz / 640 (TIM6: PSC 0, ARR 639) |
| Nyquist | 100 kHz | fₛ / 2 |
| ADC | 14-bit, 0 to 16383 | 2.75 V / 16384 = 167.8 µV per code |
| Silence | ≈ 8192 theoretical | mid-scale + op-amp offset |
| Max RMS of a sine | 5792.6 codes | 8192 / √2 |
| Block | 2048 samples = 10.24 ms | DMA buffer 4096 = 2 halves |
| CPU budget per block | 1 310 720 cycles | 10.24 ms × 128 MHz |
| S06 · report | 2 blocks = 20.48 ms | `USER_REPORT_BLOCKS 2` |
| S06 · calibration | 293 blocks ≈ 3 s, ignore the first 49 | initial stabilization |
| S06 · thresholds | ON: 2.0 × floor (+6 dB) / OFF: 1.5 × floor (+3.5 dB) | hysteresis |
| S07 · report | 4 blocks = 40.96 ms | `USER_REPORT_BLOCKS 4` |
| S07 · FFT bin | Δf = 97.656 Hz | fₛ / 2048 |
| S07 · Hann window | mean power 0.375 | window coherent power (3/8) |
| S07 · bands | LOW bins 1–40 (0.1–3.9 kHz) · MID 41–204 (4.0–19.9 kHz) · ULTRA 205–819 (20.0–80.0 kHz) | bin k = k × Δf |
| S07 · bars | 205 × 390.6 Hz (4 bins) | bar j = bins 4j to 4j + 3 |
| S07 · bar level | −40 to +87.5 dB, 0.5 dB step | 1 byte per bar |
| Serial link | 921 600 baud | 10.85 µs per character |
| Print time | S06 0.8 ms every 20.48 ms · S07 5.6 ms every 40.96 ms | at 115 200 baud S07 exceeds the 40.96 ms window (~42.7 ms) |

**Time axis:** every line carries `blk`, the block number since start-up. The monitor computes `t = blk × 10.24 ms`, i.e. the board's crystal time, exact even when blocks are lost. Each point represents the window that **ends** at that instant.

### 5. Visualization — S06

> **NOTE**: this refers to the **envelope** (the "loudness" every 20.48 ms), **not** the waveform.

| Curve | Definition |
|---|---|
| **RMS Peak per Window** (vermillion) | RMS of the louder of the 2 blocks |
| **RMS Energy per Window** (blue) | energy mean of the 2 blocks; lower than the peak for short bursts |
| Noise Floor (black) | baseline noise at start-up |
| Threshold ON (purple) / OFF (orange) | start and end of an event; orange LED on throughout the event |

### 6. Visualization — S07

Each block gets a separate FFT; the energies of 4 blocks form a **mean** (Bartlett's method), with a resolution of 97.66 Hz.

- **Panel a — bands over time:** RMS of Low (blue), Mid (green) and Ultra (vermillion) in ADC codes, log scale. Low² + Mid² + Ultra² ≈ S06 RMS².
- **Panel b — 0–80 kHz spectrum:** level of each bar in **dB re 1 code** (0 dB = 1, +20 = 10, +40 = 100, +60 = 1000). Black is the current window, sky blue the maximum (Max Hold). Vertical lines mark the band boundaries.
- **Reference example:** a 1 kHz tone with RMS 100 gives Low = 100 and one bar at +40 dB. A tone across two bars splits between them (each up to −3 dB), while the band stays exact.

### 7. Serial Output Fields

| Field | Definition | OK |
|---|---|---|
| `lost` | blocks never read | 0 |
| `late` | blocks read as DMA overwrites them | 0 |
| `clip` | samples at 0 or 16383 (saturation) | 0 |
| `events` (S06) | events since start-up | — |
| `peak` (S07) | strongest frequency of the last block, in 97.66 Hz steps | — |
| `U/L` (S07) | 20·log10(Ultra / Low): negative = low frequencies, positive = ultrasound | — |
| `blk` | block number, basis of the time axis | increases |

| When you see… | What does this mean… |
|---|---|
| Only Low high, U/L negative | human voice |
| The bands together, for an instant | a hit (clap, knock) |
| Ultra high, U/L positive | hiss, air leak, keys |
| `clip` > 0 | too close or too loud: S07 shows **fake frequencies**, move the source away |
| `lost` or `late` on the rise | the board cannot keep up: that data is **not** valid |
| Floor very different from usual | the environment is different: press RESET |

---
