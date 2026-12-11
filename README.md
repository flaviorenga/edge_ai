<p align="center">
  <img src="docs/assets/logo_gemmate_technologies.svg" alt="Gemmate Technologies" width="180">
</p>

<h1 align="center">Gemmate Technologies · AIoT R&D</h1>

<p align="center">
  <i>Ogni nostra cognizione prencipia da' sentimenti</i><br>
  <b>Leonardo da Vinci</b>
</p>

---

# STWIN.box Acoustic Node · S00–S13


| System | Board | Probe | ST Tools | Python |
| :--- | :--- | :--- | :--- | :--- |
| macOS 15.5 <br> <sub> **Apple Silicon** </sub> | STEVAL-STWINBX1 <br> <sub> **STM32U585AI** </sub> | STLINK-V3MINIE <br> <sub> **CN4 connector** </sub> | CubeProgrammer 2.23.0 · CubeMX 6.18.1 <br> <sub> **FW_U5 V1.9.0 · X-CUBE-BLE2 3.3.0 · ST Edge AI Core 4.1.0** </sub> | 3.11 <br> <sub> **conda `gemmate` · `sentinel`** </sub> |


| Program | What It Does | Output |
| :--- | :--- | :--- |
| S00 | LED blink | LED |
| S01 | STTS22H temperature, poll-mode read | UART 115200 |
| S02 | Temperature at each timer interrupt | UART 115200 |
| S03 | Temperature with timer, asynchronous read and FIFO | UART 115200 |
| S04 | I2C2 bus scan | UART 115200 |
| S05 | IIS2MDC magnetometer and small model fit on board | UART 115200 |
| S06 | Analog microphone: ADC + timer + DMA, events above threshold | UART 921600 |
| S07 | 2048-point FFT, three bands | UART 921600 + graphic monitor |
| S08 | Stop 2 and RTC wakeup every 10 s, one FFT per cycle | UART 921600 |
| S09 | S08 + Bluetooth: result to the Mac by BLE advertisement | UART 921600 + BLE |
| S10 | S08 + Wi-Fi: result to the Mac by UDP | UART 921600 + Wi-Fi |
| S11 | S09 + raw stream: 2048-sample blocks to the Mac over a BLE connection; one flag picks the S09 mode | UART 921600 + BLE + graphic monitor |
| S12 | Serial recorder: ADC + DMA, FIR and decimation to 25 kHz, 256-sample blocks to the Mac | UART 921600 + WAV on the Mac |
| S13 | S12 + log-Mel and int8 autoencoder (FC-AE) on board: anomaly score and alarm each second | UART 921600 + text monitor |


| Folder | What It Holds |
| :--- | :--- |
| `firmware/` | S00–S13 CubeMX projects; `common/front_end.h` for S12 and S13 |
| `models/` | Python of the Mac for S12–S13: front-end, features, FC-AE fit, ONNX export, C headers; every path in `paths.py` |
| `tools/` | Mac monitors and recorders, one folder per program |
| `data/` | Datasets, features, models and logs, outside GitHub except `README.md`, `MANIFEST.sha256` and the model on the board: see [`data/README.md`](data/README.md) |
| `docs/` | Datasheets and reports |
| `environment.yml` | Conda `sentinel` (S12–S13); conda `gemmate` (S00–S11) in `tools/environment.yml` |


> **NOTE:** *Section 0 runs only once per Mac. Each section S00–S13 stands alone: **Terminal 1** builds and flashes, **Terminal 2** opens the monitor.*


### 0. Mac Setup (Only Once)


#### 0.1 Tools


```bash
xcode-select --install
```


> **NOTE:** *from the web, into the default folders of the installers: VS Code, STM32CubeProgrammer 2.23.0 and STM32CubeMX 6.18.1 (st.com, myST account).*


#### 0.2 Terminal Paths


```bash
cat >> "$HOME/.zshrc" <<'EOF'
export PATH="/Applications/Visual Studio Code.app/Contents/Resources/app/bin:$PATH"
export PATH="/Applications/STMicroelectronics/STM32Cube/STM32CubeProgrammer/STM32CubeProgrammer.app/Contents/Resources/bin:$PATH"
export STM32_PRG_PATH="/Applications/STMicroelectronics/STM32Cube/STM32CubeProgrammer/STM32CubeProgrammer.app/Contents/Resources/bin"
export STM32CubeMX_PATH="/Applications/STMicroelectronics/STM32CubeMX.app/Contents/Resources"
EOF
exec zsh
```


```bash
which code STM32_Programmer_CLI
STM32_Programmer_CLI --version
```


#### 0.3 Miniconda, Repository and Python Environment


```bash
curl -L -o "$HOME/miniconda-installer.sh" https://repo.anaconda.com/miniconda/Miniconda3-latest-MacOSX-arm64.sh
bash "$HOME/miniconda-installer.sh" -b -p "$HOME/Conda"
rm "$HOME/miniconda-installer.sh"
source "$HOME/Conda/bin/activate"
conda init zsh
exec zsh
conda config --set auto_activate false
```


```bash
git clone https://github.com/glfnc/gemmate-stwinbox.git "$HOME/Gemmate/gemmate-stwinbox"
cd "$HOME/Gemmate/gemmate-stwinbox"
conda env create -f tools/environment.yml
conda activate gemmate
pip install "bleak==3.1.0"
python -c "import serial, numpy, matplotlib, bleak; print('ok')"
```


```bash
cd "$HOME/Gemmate/gemmate-stwinbox"
conda env create -f environment.yml
conda activate sentinel
python -c "import serial, numpy, scipy, soundfile, torch, onnx, onnxruntime, sklearn; print('ok')"
```

> **NOTE:** *conda `gemmate` serves S00–S11, conda `sentinel` serves S12–S13. The data of S12–S13 stay outside GitHub: [`data/README.md`](data/README.md) lists each folder and its source.*


#### 0.4 VS Code with STM32 Profile


```bash
code --profile "STM32" --install-extension stmicroelectronics.stm32-vscode-extension
code --list-extensions --show-versions --profile "STM32"
```


> **NOTE:** *the first time a project opens, the ST extension downloads CMake, Ninja and the compiler into `~/Library/Application Support/stm32cube/bundles`.*


#### 0.5 CubeMX Packs (Only to Edit the `.ioc` Files)


> **NOTE:** *STM32CubeMX → **Help → Manage embedded software packages**: STM32U5 **1.9.0** (STM32Cube MCU Packages tab) and X-CUBE-BLE2 **3.3.0** (STMicroelectronics tab).*


```bash
ls "$HOME/STM32Cube/Repository" | grep FW_U5
ls "$HOME/STM32Cube/Repository/Packs/STMicroelectronics/X-CUBE-BLE2"
```


#### 0.6 Bluetooth (S09, S11)


> **NOTE:** *System Settings → **Privacy & Security → Bluetooth** → turn on **Terminal**.*


#### 0.7 Hardware


- board out of its case, with microphone **M1** free;
- STLINK-V3MINIE probe on connector **CN4** (flat cable), probe USB-C to the Mac;
- board USB-C for power.


#### 0.8 ST Edge AI Core (Only to Generate the S13 Network Again)


> **NOTE:** *from st.com, ST Edge AI Core **4.1.0** with its CLI `stedgeai` in the PATH. The C code of the network is already in `firmware/s13_ADC_mic_DMA_FIR_AE/AI/`: the build works without it.*


```bash
stedgeai --version
```


### S00 · `s00_GPIO_blink`

LED1 and LED2 blink: a test of compiler, probe and board.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s00_GPIO_blink"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**. Then VS Code can close.*


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s00_GPIO_blink"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s00_GPIO_blink.elf" -v -rst
```


### S01 · `s01_I2C_thermo_poll_sync`

Reads the STTS22H thermometer on I2C2 in poll mode and prints the temperature.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s01_I2C_thermo_poll_sync"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 2 · Monitor (Before the Flash)**

```bash
conda activate gemmate
python -m serial.tools.miniterm "$(ls /dev/cu.usbmodem* | head -1)" 115200
```


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s01_I2C_thermo_poll_sync"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s01_I2C_thermo_poll_sync.elf" -v -rst
```

> **NOTE:** *monitor exit: **Ctrl+]**.*


### S02 · `s02_I2C_thermo_timer_IT_sync`

As S01, but each read starts at a timer interrupt.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s02_I2C_thermo_timer_IT_sync"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 2 · Monitor (Before the Flash)**

```bash
conda activate gemmate
python -m serial.tools.miniterm "$(ls /dev/cu.usbmodem* | head -1)" 115200
```


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s02_I2C_thermo_timer_IT_sync"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s02_I2C_thermo_timer_IT_sync.elf" -v -rst
```


### S03 · `s03_I2C_thermo_timer_IT_async_FIFO`

Timer with interrupt, asynchronous I2C read and samples in a FIFO.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s03_I2C_thermo_timer_IT_async_FIFO"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 2 · Monitor (Before the Flash)**

```bash
conda activate gemmate
python -m serial.tools.miniterm "$(ls /dev/cu.usbmodem* | head -1)" 115200
```


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s03_I2C_thermo_timer_IT_async_FIFO"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s03_I2C_thermo_timer_IT_async_FIFO.elf" -v -rst
```


### S04 · `s04_I2C_scanner`

Scan of the 7-bit addresses of the I2C2 bus: prints the devices that answer.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s04_I2C_scanner"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 2 · Monitor (Before the Flash)**

```bash
conda activate gemmate
python -m serial.tools.miniterm "$(ls /dev/cu.usbmodem* | head -1)" 115200
```


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s04_I2C_scanner"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s04_I2C_scanner.elf" -v -rst
```


### S05 · `s05_I2C_magneto_timer_IT_async_FIFO_tiny_ML`

IIS2MDC magnetometer on a timer with FIFO; with the `s` key it collects data, trains a small model on board and prints a score.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s05_I2C_magneto_timer_IT_async_FIFO_tiny_ML"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 2 · Monitor (Before the Flash)**

```bash
conda activate gemmate
python -m serial.tools.miniterm "$(ls /dev/cu.usbmodem* | head -1)" 115200
```


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s05_I2C_magneto_timer_IT_async_FIFO_tiny_ML"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s05_I2C_magneto_timer_IT_async_FIFO_tiny_ML.elf" -v -rst
```

> **NOTE:** *in Terminal 2 press **`s`**: data collection, model fit, then one line per sample with `x y z`, `score` and label.*


### S06 · `s06_ADC_mic_timer_DMA`

IMP23ABSU analog microphone: ADC1 at 200 kHz with TIM6 and DMA, threshold from the background, events and `lost`/`late`/`clip` counters.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s06_ADC_mic_timer_DMA"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 2 · Monitor (Before the Flash)**

```bash
conda activate gemmate
python -m serial.tools.miniterm "$(ls /dev/cu.usbmodem* | head -1)" 921600
```


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s06_ADC_mic_timer_DMA"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s06_ADC_mic_timer_DMA.elf" -v -rst
```


### S07 · `s07_ADC_mic_DMA_FFT`

2048-point FFT on board, bands 0.1–4, 4–20 and 20–80 kHz; two firmware versions (reference `main.c`, `test/main_test.c` with spectrum) and an automatic test session.
Report: [`docs/reports/s07_report.pdf`](docs/reports/s07_report.pdf).


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s07_ADC_mic_DMA_FFT"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


#### S07.1 Reference + Cycle Monitor (Terminal 1)

```bash
conda activate gemmate
R="$HOME/Gemmate/gemmate-stwinbox"
FW="$R/firmware/s07_ADC_mic_DMA_FFT"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s07_ADC_mic_DMA_FFT.elf" -v -rst
python "$R/tools/s07_python_monitor/s07_python_monitor_DWT.py"
```


#### S07.2 Spectrum + FFT Monitor (Terminal 1)

```bash
conda activate gemmate
R="$HOME/Gemmate/gemmate-stwinbox"
FW="$R/firmware/s07_ADC_mic_DMA_FFT"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"

cp "$FW/Core/Src/main.c" /tmp/s07_main_source.c
cp "$FW/test/main_test.c" "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug" && STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s07_ADC_mic_DMA_FFT.elf" -v -rst
cp /tmp/s07_main_source.c "$FW/Core/Src/main.c"
git -C "$R" diff --quiet -- "$FW/Core/Src/main.c" && echo "main.c ripristinato"

python "$R/tools/s07_python_monitor/s07_python_monitor_FFT.py"
```

> **NOTE:** *keys: `r` resets the Max Hold, `e` exports the figure. Data in `tools/s07_python_monitor/data/`, outside GitHub.*


#### S07.3 Full Test Session (Terminal 1)

```bash
conda activate gemmate
zsh "$HOME/Gemmate/gemmate-stwinbox/tools/s07_python_session/s07_session.sh" full 50     # oppure: trial 50
```

> **NOTE:** *audio output on the **Mac speakers**. When the voice asks, unplug and reconnect the board USB-C. Results in `tools/s07_python_monitor/data/session_<data>_<ora>_<modalità>_mac/`; at the end the script restores `main.c`.*


### S08 · `s08_STOP2_RTC_mic_FFT`

Stop 2 with RTC wakeup every 10 s: 0.5 s warm-up, one ADC + DMA block, FFT and one UART line.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s08_STOP2_RTC_mic_FFT"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 2 · Monitor with Times (Before the Flash)**

```bash
conda activate gemmate
python - "$(ls /dev/cu.usbmodem* | head -1)" <<'EOF'
import sys, time, serial
port = serial.Serial(sys.argv[1], 921600, timeout=1)
last = time.time()
while True:
    line = port.readline().decode(errors='replace').strip()
    if line:
        now = time.time()
        print(f'{now - last:6.2f} s | {line}', flush=True)
        last = now
EOF
```


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s08_STOP2_RTC_mic_FFT"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s08_STOP2_RTC_mic_FFT.elf" -v -rst
```

> **NOTE:** *after each flash, unplug the board USB-C for 5 s and reconnect it. You should see one `wake` line every 10.0 s.*


**Terminal 1 · Power Test (`TEST_POWER = 1`, Optional)**

```bash
R="$HOME/Gemmate/gemmate-stwinbox"
FW="$R/firmware/s08_STOP2_RTC_mic_FFT"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
sed -i '' -E 's/^(#define TEST_POWER[[:space:]]+)0/\11/' "$FW/Core/Src/main.c"
grep -n "define TEST_POWER" "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s08_STOP2_RTC_mic_FFT.elf" -v -rst
```

```bash
git -C "$R" checkout -- "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s08_STOP2_RTC_mic_FFT.elf" -v -rst
```

> **NOTE:** *the first block turns on the `test` lines, the second restores `main.c` and flashes the normal version again. Power cycle after each flash.*


### S09 · `s09_STOP2_RTC_mic_FFT_BLE`

S08 + Bluetooth (BlueNRG-M2SA): after each FFT the result goes to the Mac in a short non-connectable BLE advertisement; only the RTC wakes the board.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s09_STOP2_RTC_mic_FFT_BLE"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 2 · Monitor with Times (Before the Flash)**

```bash
conda activate gemmate
python - "$(ls /dev/cu.usbmodem* | head -1)" <<'EOF'
import sys, time, serial
port = serial.Serial(sys.argv[1], 921600, timeout=1)
last = time.time()
while True:
    line = port.readline().decode(errors='replace').strip()
    if line:
        now = time.time()
        print(f'{now - last:6.2f} s | {line}', flush=True)
        last = now
EOF
```


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s09_STOP2_RTC_mic_FFT_BLE"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s09_STOP2_RTC_mic_FFT_BLE.elf" -v -rst
```

> **NOTE:** *unplug the board USB-C for 5 s and reconnect it. In Terminal 2 you should see the line `ble | init 00 | …`, then one line `wake … | ble 00` every 10.0 s.*


**Terminal 1 · BLE Monitor**

```bash
conda activate gemmate
python "$HOME/Gemmate/gemmate-stwinbox/tools/s09_python_monitor/s09_ble_monitor.py"
```

> **NOTE:** *one data line per `wake` with the same values as Terminal 2, then one `burst` line; **Ctrl+C** = exit.*


**Terminal 1 · Power Test (`TEST_POWER = 1`, Optional)**

```bash
R="$HOME/Gemmate/gemmate-stwinbox"
FW="$R/firmware/s09_STOP2_RTC_mic_FFT_BLE"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
sed -i '' -E 's/^(#define TEST_POWER[[:space:]]+)0/\11/' "$FW/Core/Src/main.c"
grep -n "define TEST_POWER" "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s09_STOP2_RTC_mic_FFT_BLE.elf" -v -rst
```

```bash
git -C "$R" checkout -- "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s09_STOP2_RTC_mic_FFT_BLE.elf" -v -rst
```

> **NOTE:** *`test | stop 2 | sleep 1 | irq 0` lines at each cycle; power cycle after each flash.*


### S10 · `s10_STOP2_RTC_mic_FFT_WiFi`

S08 + Wi-Fi (EMW3080, ST `mx_wifi` driver): after each FFT the result reaches the Mac as one UDP packet; only the RTC wakes the board.


**Wi-Fi Setup (First Time Only)**

```bash
ipconfig getifaddr en0
cat > "$HOME/Gemmate/gemmate-stwinbox/firmware/s10_STOP2_RTC_mic_FFT_WiFi/WiFi/wifi_config.h" <<'EOF'
#ifndef WIFI_CONFIG_H
#define WIFI_CONFIG_H

#define WIFI_SSID         "NOME_RETE"
#define WIFI_PASSWORD     "PASSWORD_RETE"
#define WIFI_DEST_IP      {192, 168, 1, 20}
#define WIFI_DEST_PORT    5010

#endif /* WIFI_CONFIG_H */
EOF
```

> **NOTE:** *WPA2-Personal network at 2.4 GHz, the same one as the Mac. In `wifi_config.h` write the network name, its password and the Mac IP from the first command; the file stays out of GitHub.*


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s10_STOP2_RTC_mic_FFT_WiFi"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 2 · Monitor with Times (Before the Flash)**

```bash
conda activate gemmate
python - "$(ls /dev/cu.usbmodem* | head -1)" <<'EOF'
import sys, time, serial
port = serial.Serial(sys.argv[1], 921600, timeout=1)
last = time.time()
while True:
    line = port.readline().decode(errors='replace').strip()
    if line:
        now = time.time()
        print(f'{now - last:6.2f} s | {line}', flush=True)
        last = now
EOF
```


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s10_STOP2_RTC_mic_FFT_WiFi"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s10_STOP2_RTC_mic_FFT_WiFi.elf" -v -rst
```

> **NOTE:** *unplug the board USB-C for 5 s and reconnect it. In Terminal 2 you should see the line `wifi | init 00 | …`, then one line `wake … | wifi 20` every 10.0 s.*


**Terminal 1 · Wi-Fi Monitor**

```bash
conda activate gemmate
python "$HOME/Gemmate/gemmate-stwinbox/tools/s10_python_monitor/s10_wifi_monitor.py"
```

> **NOTE:** *one line per `wake` with the same values as Terminal 2 and the board IP; **Ctrl+C** = exit. If macOS asks, allow network access for Python.*


**Terminal 1 · Power Test (`TEST_POWER = 1`, Optional)**

```bash
R="$HOME/Gemmate/gemmate-stwinbox"
FW="$R/firmware/s10_STOP2_RTC_mic_FFT_WiFi"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
sed -i '' -E 's/^(#define TEST_POWER[[:space:]]+)0/\11/' "$FW/Core/Src/main.c"
grep -n "define TEST_POWER" "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s10_STOP2_RTC_mic_FFT_WiFi.elf" -v -rst
```

```bash
git -C "$R" checkout -- "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s10_STOP2_RTC_mic_FFT_WiFi.elf" -v -rst
```

> **NOTE:** *`test | stop 1 | sleep 1 | irq 0` lines at each cycle; power cycle after each flash.*


### S11 · `s11_STOP2_RTC_mic_FFT_BLE_stream`

One flag in `main.c`, two modes: `ULTRA_LOW_POWER = 1` is S09 (Stop 2, RTC, FFT on board, BLE advertisement); `ULTRA_LOW_POWER = 0` (default) keeps the board awake and sends raw blocks of 2048 samples at 200 kHz to the Mac over a BLE connection, as 68-byte notifications with a packet counter. The Mac monitor writes the blocks to disk and shows band levels above the normal sound, spectrum and spectrogram.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s11_STOP2_RTC_mic_FFT_BLE_stream"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 2 · Monitor with Times (Before the Flash)**

```bash
conda activate gemmate
python - "$(ls /dev/cu.usbmodem* | head -1)" <<'EOF'
import sys, time, serial
port = serial.Serial(sys.argv[1], 921600, timeout=1)
last = time.time()
while True:
    line = port.readline().decode(errors='replace').strip()
    if line:
        now = time.time()
        print(f'{now - last:6.2f} s | {line}', flush=True)
        last = now
EOF
```


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s11_STOP2_RTC_mic_FFT_BLE_stream"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s11_STOP2_RTC_mic_FFT_BLE_stream.elf" -v -rst
```

> **NOTE:** *unplug the board USB-C for 5 s and reconnect it. In Terminal 2 you should see the lines `S11 | … | ULP 0` and `ble | init 00 | …`, then nothing else: the data goes only over BLE.*


**Terminal 1 · Stream Monitor**

```bash
conda activate gemmate
python "$HOME/Gemmate/gemmate-stwinbox/tools/s11_python_monitor/s11_python_monitor.py"
```

> **NOTE:** *keep the room quiet for the first 10 s: the view learns the normal sound from the first 16 blocks. Then one line per second with `packet 68 B`, about 7 kB/s, `lost 0` and `total`; the window shows (a) the level of each band above the normal one, red over +10 dB, (b) the spectrum of the last 8 blocks over the normal one, (c) the spectrogram of the last 60 s; **Ctrl+C** = exit. Data in `tools/s11_python_monitor/data/s11_<date>_<time>/` (`blocks.bin` + `meta.json`), outside GitHub.*


**Terminal 1 · View of a Session File**

```bash
conda activate gemmate
python "$HOME/Gemmate/gemmate-stwinbox/tools/s11_python_monitor/s11_view.py" "" 0
```

> **NOTE:** *`""` = last session, or a session folder; the second value is the speed: `1` real time, `4` four times faster, `0` all blocks at once. It prints each alarm change and the share of blocks in alarm per band, and writes `view_<block>.pdf` and `.png` into the session folder. For one block with its waveform: `s11_plot.py <session folder> <block index>`.*


**Terminal 1 · Ultra-Low-Power Mode (`ULTRA_LOW_POWER = 1`, Optional)**

```bash
R="$HOME/Gemmate/gemmate-stwinbox"
FW="$R/firmware/s11_STOP2_RTC_mic_FFT_BLE_stream"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
sed -i '' -E 's/^(#define ULTRA_LOW_POWER[[:space:]]+)0/\11/' "$FW/Core/Src/main.c"
grep -n "define ULTRA_LOW_POWER" "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s11_STOP2_RTC_mic_FFT_BLE_stream.elf" -v -rst
```

```bash
git -C "$R" checkout -- "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s11_STOP2_RTC_mic_FFT_BLE_stream.elf" -v -rst
```

> **NOTE:** *the first block turns on the S09 mode (`ULP 1`, one `wake … | ble 00` line every 10.0 s), the second restores `main.c` and the stream mode. In this mode the S09 BLE monitor (`tools/s09_python_monitor/s09_ble_monitor.py`) reads the board with the same values as Terminal 2. Power cycle after each flash.*


### S12 · `s12_ADC_mic_DMA_FIR_UART_rec`

Serial recorder: ADC1 at 200 kHz with TIM6 and DMA, FIR low-pass of 86 taps and decimation by 8 to 25 kHz (`firmware/common/front_end.h`, from `models/front_end.py`); each 256-sample block goes to the Mac as a 528-byte packet at 921600 Bd. The Mac writes the WAV file, the packet index and the metadata. With `FRONT_END_TEST = 1` the board also sends its log-Mel frame, for the twin check with Python.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s12_ADC_mic_DMA_FIR_UART_rec"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s12_ADC_mic_DMA_FIR_UART_rec"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s12_ADC_mic_DMA_FIR_UART_rec.elf" -v -rst
```


**Terminal 1 · Recorder**

```bash
conda activate sentinel
python "$HOME/Gemmate/gemmate-stwinbox/tools/s12_python_recorder/s12_recorder.py" test 0.5
```

> **NOTE:** *arguments: label and minutes (`0` = until **Ctrl+C**). One line per second with `pkt/s`, `kB/s`, `lost`, `dup`, `cyc`, `clip` and `rms`, then `file | audio.wav` and `exit | total … | lost 0`. Data in `data/raw/bench_fan/s12_<date>_<time>_<label>/` (`audio.wav`, `packets.bin`, `meta.json`), outside GitHub; for a bench session the label is `<session>_<kind>` (e.g. `s5_normal`) and `note.txt` holds the hand notes `mm:ss mm:ss text`.*


**Terminal 1 · Front-End Twin Check (`FRONT_END_TEST = 1`, Optional)**

```bash
R="$HOME/Gemmate/gemmate-stwinbox"
FW="$R/firmware/s12_ADC_mic_DMA_FIR_UART_rec"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
sed -i '' -E 's/^(#define FRONT_END_TEST[[:space:]]+)0/\11/' "$FW/Core/Src/main.c"
grep -n "define FRONT_END_TEST" "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s12_ADC_mic_DMA_FIR_UART_rec.elf" -v -rst
conda activate sentinel
python "$R/tools/s12_python_recorder/s12_twin.py" 30
```

```bash
git -C "$R" checkout -- "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s12_ADC_mic_DMA_FIR_UART_rec.elf" -v -rst
```

> **NOTE:** *the first block turns on the Mel packets and compares 30 log-Mel frames of the board with Python: last line `sum | 30 frames | max diff … | limit 1e-03 | pass`. The second block restores `main.c` and the recorder mode.*


### S13 · `s13_ADC_mic_DMA_FIR_AE`

S12 front-end plus log-Mel on board (FFT 512, 64 Mel bands 50–8000 Hz) and the int8 autoencoder FC-AE (`AI/App`, from ST Edge AI Core): one score per window of 5 frames, the mean of 98 windows each second, alarm above the threshold `THR` of `Core/Inc/ae_norm.h`. At boot `TEST1` and `TEST2` check the network against the Mac values; `AE_VAL = 1` turns on the validation over the UART. Model on the board: `data/artifacts/fcae_bench_fan/bench_ae_int8.onnx`.


**Open and Configure (First Time Only)**

```bash
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s13_ADC_mic_DMA_FIR_AE"
```

> **NOTE:** *in VS Code: **Yes, I trust the authors** → **Debug** preset → **⇧⌘P → CMake: Configure**.*


**Terminal 1 · Build and Flash**

```bash
FW="$HOME/Gemmate/gemmate-stwinbox/firmware/s13_ADC_mic_DMA_FIR_AE"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s13_ADC_mic_DMA_FIR_AE.elf" -v -rst
```


**Terminal 1 · Monitor**

```bash
conda activate sentinel
python "$HOME/Gemmate/gemmate-stwinbox/tools/s13_python_monitor/s13_monitor.py" 20
```

> **NOTE:** *reset over SWD, then 20 s of lines: `S13 | CLOCK 128000000 Hz | … | THR …`, `TEST1`, `TEST2`, one `AE` line per second (score, load, `lost`, alarm) and `CYC` lines with the cycles of each stage; at the end `sum` and `cyc`. Log in `data/logs/s13/mon_<date>_<time>.txt`, outside GitHub.*


**Terminal 1 · Live Session Analysis**

```bash
conda activate sentinel
D="$HOME/Gemmate/gemmate-stwinbox/data/logs/s13"
python "$HOME/Gemmate/gemmate-stwinbox/tools/s13_python_monitor/s13_live.py" "$D/mon_20261208_185627_s5.txt" "$D/mon_20261208_185627_s5_note.txt"
```

> **NOTE:** *the note file holds one line per phase change (`HH:MM:SS normal`, with `off`, `intake`, `medium`, `tape`) and one line per noise span (`HH:MM:SS HH:MM:SS text`). Output: alarms and median score per phase, and alarms per hour of the normal sound with and without the noise spans.*


**Terminal 1 · Validation over the UART (`AE_VAL = 1`, Optional)**

```bash
R="$HOME/Gemmate/gemmate-stwinbox"
FW="$R/firmware/s13_ADC_mic_DMA_FIR_AE"
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja | head -1)"
sed -i '' -E 's/^(#define AE_VAL[[:space:]]+)0/\11/' "$FW/Core/Src/main.c"
grep -n "define AE_VAL" "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s13_ADC_mic_DMA_FIR_AE.elf" -v -rst
conda activate sentinel
python "$R/tools/s13_python_monitor/s13_validation.py"
```

```bash
git -C "$R" checkout -- "$FW/Core/Src/main.c"
"$NINJA" -C "$FW/build/Debug"
STM32_Programmer_CLI -c port=SWD mode=UR -w "$FW/build/Debug/s13_ADC_mic_DMA_FIR_AE.elf" -v -rst
```

> **NOTE:** *the first block turns on the validation mode: the Mac sends the windows of `data/artifacts/fcae_bench_fan/bench_ae_val.npz` to the board and compares each output with the int8 ONNX (`diff`, `same … windows bit for bit`, `score`, `time`). The second block restores `main.c` and the live mode.*


**Terminal 1 · C Headers from the Mac (Only for a New Model)**

```bash
conda activate sentinel
R="$HOME/Gemmate/gemmate-stwinbox"
python "$R/models/front_end.py"
python "$R/models/ae_vector.py" bench
git -C "$R" status --short firmware
```

> **NOTE:** *`front_end.py` writes `firmware/common/front_end.h`; `ae_vector.py bench` writes `Core/Inc/ae_norm.h` and `Core/Inc/ae_test_vector.h` from `data/artifacts/fcae_bench_fan/`. With the same model `git status` shows no change. The C code of the network in `AI/App` comes from ST Edge AI Core on `bench_ae_int8.onnx`.*

---
