<p align="center">
  <img src="docs/assets/logo_gemmate_technologies.svg" alt="Gemmate Technologies" width="180">
</p>

<h1 align="center">Gemmate Technologies</h1>

---

# STWIN.box Acoustic Node · S00–S13


| Firmware | What the Board Does | Output |
| :--- | :--- | :--- |
| `s00_GPIO_blink` | LED blink | LED |
| `s01_I2C_thermo_poll_sync` | STTS22H temperature, poll read | UART 115200 |
| `s02_I2C_thermo_timer_IT_sync` | Temperature at each timer interrupt | UART 115200 |
| `s03_I2C_thermo_timer_IT_async_FIFO` | Temperature with timer, asynchronous read, FIFO | UART 115200 |
| `s04_I2C_scanner` | Scan of the I2C2 bus | UART 115200 |
| `s05_I2C_magneto_timer_IT_async_FIFO_tiny_ML` | IIS2MDC magnetometer, small model fit on board (key `s`) | UART 115200 |
| `s06_ADC_mic_timer_DMA` | Microphone: ADC 200 kHz + timer + DMA, events above a threshold | UART 921600 |
| `s07_ADC_mic_DMA_FFT` | 2048-point FFT, three bands | UART 921600 + Mac monitor |
| `s08_STOP2_RTC_mic_FFT` | Stop 2, RTC wakeup every 10 s, one FFT per cycle | UART 921600 |
| `s09_STOP2_RTC_mic_FFT_BLE` | S08 + result to the Mac by BLE advertisement | BLE |
| `s10_STOP2_RTC_mic_FFT_WiFi` | S08 + result to the Mac by UDP | Wi-Fi |
| `s11_STOP2_RTC_mic_FFT_BLE_stream` | Raw 2048-sample blocks to the Mac over BLE (flag: S09 mode) | BLE + Mac monitor |
| `s12_ADC_mic_DMA_FIR_UART_rec` | FIR and decimation to 25 kHz, audio to the Mac | UART 921600 + WAV |
| `s13_ADC_mic_DMA_FIR_AE` | S12 + log-Mel + int8 autoencoder: anomaly score and alarm each second | UART 921600 + Mac monitor |


> **NOTE:** *macOS on Apple Silicon, STEVAL-STWINBX1, STLINK-V3MINIE probe on **CN4**. Never press the RESET button of the board: the scripts reset the board by software.*


## 1. Check the Mac

```bash
bash <<'EOF'
row() { printf '%-22s | %s\n' "$1" "$2"; }
yes() { [ "$2" = 0 ] && row "$1" "OK" || row "$1" "ABSENT"; }
CODE="/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"
REPO="$HOME/Gemmate/gemmate-stwinbox"
CONDA=""
for c in "$HOME/Conda" "$HOME/miniconda3" "$HOME/anaconda3" /opt/miniconda3 /opt/anaconda3; do
  [ -x "$c/bin/conda" ] && { CONDA="$c/bin/conda"; break; }
done
xcode-select -p >/dev/null 2>&1; yes "2.1 Xcode tools" $?
[ -x "$CODE" ]; yes "2.2 VS Code" $?
[ -n "$(find /Applications -maxdepth 9 -name STM32_Programmer_CLI -type f 2>/dev/null | head -1)" ]; yes "2.2 CubeProgrammer" $?
[ -n "$(find /Applications -maxdepth 4 -name 'STM32CubeMX.app' 2>/dev/null | head -1)" ]; yes "2.2 CubeMX" $?
grep -q STM32_PRG_PATH "$HOME/.zshrc" 2>/dev/null; yes "2.3 Terminal paths" $?
[ -n "$CONDA" ]; yes "2.4 Miniconda" $?
[ -d "$REPO/.git" ]; yes "2.5 Repository" $?
for e in "gemmate:serial, numpy, matplotlib, bleak" "sentinel:serial, numpy, scipy, soundfile, torch, onnx, onnxruntime, sklearn"; do
  name="${e%%:*}"
  if [ -n "$CONDA" ] && "$CONDA" env list | grep -qw "$name"; then
    "$CONDA" run -n "$name" python -c "import ${e#*:}" >/dev/null 2>&1 \
      && row "2.6 Conda $name" "OK" || row "2.6 Conda $name" "PARTIAL"
  else
    row "2.6 Conda $name" "ABSENT"
  fi
done
[ -x "$CODE" ] && "$CODE" --list-extensions --profile "STM32" 2>/dev/null | grep -q stmicroelectronics.stm32-vscode-extension; yes "2.7 VS Code STM32" $?
ls "$HOME/STM32Cube/Repository" 2>/dev/null | grep -q 'FW_U5_V1.9.0'; yes "2.8 Pack FW_U5 1.9.0" $?
[ -d "$HOME/STM32Cube/Repository/Packs/STMicroelectronics/X-CUBE-BLE2/3.3.0" ]; yes "2.8 Pack BLE2 3.3.0" $?
command -v stedgeai >/dev/null 2>&1; yes "2.9 ST Edge AI Core" $?
EOF
```

> **NOTE:** *in section 2 run only the steps with `ABSENT`. `PARTIAL` = a conda environment without some package: `conda env remove -n <name>`, then step 2.6 again.*


## 2. Install What Is Absent

**2.1 Xcode Tools**

```bash
xcode-select --install
```

**2.2 VS Code, STM32CubeProgrammer 2.23.0, STM32CubeMX 6.18.1**

> **NOTE:** *from the web (st.com with a myST account), into the default folder of each installer.*

**2.3 Terminal Paths**

```bash
P=$(dirname "$(find /Applications -maxdepth 9 -name STM32_Programmer_CLI -type f | head -1)")
M=$(find /Applications -maxdepth 4 -name 'STM32CubeMX.app' | head -1)
cat >> "$HOME/.zshrc" <<EOF
export PATH="/Applications/Visual Studio Code.app/Contents/Resources/app/bin:$P:\$PATH"
export STM32_PRG_PATH="$P"
export STM32CubeMX_PATH="$M/Contents/Resources"
EOF
exec zsh
```

**2.4 Miniconda**

```bash
curl -L -o "$HOME/miniconda-installer.sh" https://repo.anaconda.com/miniconda/Miniconda3-latest-MacOSX-arm64.sh
bash "$HOME/miniconda-installer.sh" -b -p "$HOME/Conda"
rm "$HOME/miniconda-installer.sh"
source "$HOME/Conda/bin/activate"
conda init zsh
exec zsh
conda config --set auto_activate false
```

**2.5 Repository**

```bash
git clone https://github.com/glfnc/gemmate-stwinbox.git "$HOME/Gemmate/gemmate-stwinbox"
```

> **NOTE:** *private repository: ask the owner for GitHub access first.*

**2.6 Conda Environments**

```bash
cd "$HOME/Gemmate/gemmate-stwinbox"
conda env create -f tools/environment.yml
conda run -n gemmate pip install "bleak==3.1.0"
conda env create -f environment.yml
```

> **NOTE:** *`gemmate` for S00–S11, `sentinel` for S12–S13. Create only the absent one.*

**2.7 VS Code STM32 Extension**

```bash
code --profile "STM32" --install-extension stmicroelectronics.stm32-vscode-extension
code --profile "STM32" "$HOME/Gemmate/gemmate-stwinbox/firmware/s00_GPIO_blink"
```

> **NOTE:** *at the first start the extension downloads CMake, Ninja and the compiler; then VS Code can close.*

**2.8 CubeMX Packs (Only to Edit the `.ioc` Files)**

> **NOTE:** *STM32CubeMX → **Help → Manage embedded software packages**: STM32U5 **1.9.0** and X-CUBE-BLE2 **3.3.0**.*

**2.9 ST Edge AI Core (Only for a New S13 Network)**

> **NOTE:** *from st.com, ST Edge AI Core **4.1.0** with the CLI `stedgeai` in the PATH.*

**2.10 Once per Mac, by Hand**

- System Settings → **Privacy & Security → Bluetooth** → **Terminal** on (S09, S11);
- probe on **CN4** (flat cable) with the probe USB-C to the Mac, board USB-C for power, microphone **M1** free.

**2.11 Wi-Fi File (Only for S10)**

```bash
ipconfig getifaddr en0
cat > "$HOME/Gemmate/gemmate-stwinbox/firmware/s10_STOP2_RTC_mic_FFT_WiFi/WiFi/wifi_config.h" <<'EOF'
#ifndef WIFI_CONFIG_H
#define WIFI_CONFIG_H
#define WIFI_SSID         "NETWORK_NAME"
#define WIFI_PASSWORD     "NETWORK_PASSWORD"
#define WIFI_DEST_IP      {192, 168, 1, 20}
#define WIFI_DEST_PORT    5010
#endif /* WIFI_CONFIG_H */
EOF
```

> **NOTE:** *2.4 GHz WPA2 network, the same as the Mac; write the name, the password and the Mac IP from the first line. The file stays out of GitHub.*


## 3. Build and Flash a Firmware

Change only the first line, `FW=`, with a name from the table:

```bash
bash <<'EOF'
FW=s00_GPIO_blink
R="$HOME/Gemmate/gemmate-stwinbox"
BUN="$HOME/Library/Application Support/stm32cube/bundles"
CMAKE=$(find "$BUN" -type f -path '*/CMake.app/Contents/bin/cmake' | sort | tail -1)
NINJA=$(find "$BUN" -type f -name ninja | sort | tail -1)
TC=$(dirname "$(find "$BUN" -type f -name arm-none-eabi-gcc | sort | tail -1)")
CLI=$(find /Applications -maxdepth 9 -name STM32_Programmer_CLI -type f | head -1)
cd "$R/firmware/$FW" || exit 1
[ -d build/Debug ] || PATH="$TC:$PATH" "$CMAKE" --preset Debug -DCMAKE_MAKE_PROGRAM="$NINJA" || exit 1
PATH="$TC:$PATH" "$CMAKE" --build build/Debug || exit 1
for TRY in 1 2; do
  "$CLI" -c port=SWD mode=UR -w "build/Debug/$FW.elf" -v -rst > /tmp/flash.log 2>&1
  grep -q "Download verified successfully" /tmp/flash.log && { echo "flash | ok | $FW"; exit 0; }
  sleep 2
done
tail -5 /tmp/flash.log; echo "flash | FAIL | $FW"; exit 1
EOF
```

> **NOTE:** *last line `flash | ok | <firmware>`. S08–S11: after the flash, unplug the board USB-C for 5 s. For the UART text open the monitor of section 5 in a second terminal before the flash.*


## 4. Optional Versions

| Firmware | Change | Version |
| :--- | :--- | :--- |
| `s07_ADC_mic_DMA_FFT` | `cp test/main_test.c Core/Src/main.c` | Spectrum for the FFT monitor |
| `s08_STOP2_RTC_mic_FFT`<br>`s09_STOP2_RTC_mic_FFT_BLE`<br>`s10_STOP2_RTC_mic_FFT_WiFi` | `TEST_POWER` → 1 | `test` lines for the power checks |
| `s11_STOP2_RTC_mic_FFT_BLE_stream` | `ULTRA_LOW_POWER` → 1 | S09 mode |
| `s12_ADC_mic_DMA_FIR_UART_rec` | `FRONT_END_TEST` → 1 | log-Mel packets for `s12_twin.py` |
| `s13_ADC_mic_DMA_FIR_AE` | `AE_VAL` → 1 | Validation for `s13_validation.py` |

Change only the two names, then run section 3 with the same `FW=`:

```bash
FW=s13_ADC_mic_DMA_FIR_AE
FLAG=AE_VAL
sed -i '' -E "s/^(#define $FLAG[[:space:]]+)0/\11/" "$HOME/Gemmate/gemmate-stwinbox/firmware/$FW/Core/Src/main.c"
grep -n "define $FLAG" "$HOME/Gemmate/gemmate-stwinbox/firmware/$FW/Core/Src/main.c"
```

Back to the normal version, then section 3 again:

```bash
git -C "$HOME/Gemmate/gemmate-stwinbox" checkout -- "firmware/$FW/Core/Src/main.c"
```


## 5. Run a Mac Tool

Change only the environment, the path and the arguments, with a row of the table:

```bash
conda activate sentinel
python "$HOME/Gemmate/gemmate-stwinbox/tools/s13_python_monitor/s13_monitor.py" 20
```

| Path | Conda | Arguments | For |
| :--- | :--- | :--- | :--- |
| `tools/s07_python_monitor/s07_python_monitor_DWT.py` | `gemmate` | | S07, cycles per block |
| `tools/s07_python_monitor/s07_python_monitor_FFT.py` | `gemmate` | | S07 spectrum version (keys `r`, `e`) |
| `tools/s09_python_monitor/s09_ble_monitor.py` | `gemmate` | | S09 and S11 in S09 mode |
| `tools/s10_python_monitor/s10_wifi_monitor.py` | `gemmate` | | S10 |
| `tools/s11_python_monitor/s11_python_monitor.py` | `gemmate` | | S11 stream (quiet room for the first 10 s) |
| `tools/s11_python_monitor/s11_view.py` | `gemmate` | `"" 0` | S11 session file (`""` = last one, `0` = at once) |
| `tools/s11_python_monitor/s11_plot.py` | `gemmate` | `<session folder> <block>` | One S11 block |
| `tools/s12_python_recorder/s12_recorder.py` | `sentinel` | none, or `--dataset … --label … --minutes …` | S12 dataset, section 6 |
| `tools/s12_python_recorder/s12_twin.py` | `sentinel` | `30` | S12 with `FRONT_END_TEST` = 1 |
| `tools/s13_python_monitor/s13_monitor.py` | `sentinel` | `20` | S13, 20 s of lines and a summary |
| `tools/s13_python_monitor/s13_live.py` | `sentinel` | `<log> <note>` | S13 log of `data/logs/s13/` |
| `tools/s13_python_monitor/s13_validation.py` | `sentinel` | | S13 with `AE_VAL` = 1 |
| `models/front_end.py` | `sentinel` | | Writes `firmware/common/front_end.h` |
| `models/ae_vector.py` | `sentinel` | `bench` | Writes the S13 headers `ae_norm.h`, `ae_test_vector.h` |

> **NOTE:** *UART text (S01–S05 at `115200`, S06 and S08–S11 at `921600`, exit **Ctrl+]**): `conda activate gemmate`, then `python -m serial.tools.miniterm "$(ls /dev/cu.usbmodem* | head -1)" 115200`.*

> **NOTE:** *S07 full test session: `zsh "$HOME/Gemmate/gemmate-stwinbox/tools/s07_python_session/s07_session.sh" full 50` (sound from the Mac speakers). Logs and data stay out of GitHub: see [`data/README.md`](data/README.md).*


## 6. Record a Dataset with S12

S12 without a build:

```bash
bash "$HOME/Gemmate/gemmate-stwinbox/tools/s12_python_recorder/s12_flash.sh"
```

Then the recorder:

```bash
conda activate sentinel
python "$HOME/Gemmate/gemmate-stwinbox/tools/s12_python_recorder/s12_recorder.py"
```

> **NOTE:** *four questions: **dataset** (a number from the list or a new name, e.g. `pump_a`), **label** (the class, e.g. `normal`), **minutes** (Enter = `0` = until **Ctrl+C**), **note** (free text or Enter). Names: lower case, digits, `_`, `-`. After 3 s of check, **Enter** to start, **q** to exit.*

> **NOTE:** *in the session: **Enter** opens a mark and stops the status lines, then the text + **Enter** closes the mark (Enter alone = mark without text); the mark covers the keys too. **Ctrl+C** = stop. Each second: about `97.7 pkt/s` and `lost 0`.*

> **NOTE:** *one folder per session, `data/raw/<dataset>/s12_<date>_<time>_<label>/`, with `audio.wav` (25 kHz, 16 bit), `packets.bin`, `meta.json` and `note.txt` (`start end text` per mark). For a session with no keys in the WAV: `--dataset pump_a --label normal --minutes 10`.*

---
