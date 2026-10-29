<p align="center">
  <img src="docs/assets/logo_gemmate_technologies.svg" alt="Gemmate Technologies" width="180">
</p>

<h1 align="center">Gemmate Technologies · AIoT R&D</h1>

<p align="center">
  <i>Ogni nostra cognizione prencipia da' sentimenti</i><br>
  <b>Leonardo da Vinci</b>
</p>

---

## Nodo Acustico STWIN.box — S07

**S07** acquisisce il segnale del microfono analogico e calcola sulla scheda **a quali frequenze** arriva il suono (FFT). Un monitor Python mostra i dati in tempo reale e li salva in file CSV.

**Report S07:** [`docs/reports/s07_report.pdf`](docs/reports/s07_report.pdf), verifica sperimentale della catena di acquisizione (microfono → ADC → DMA → FFT) in due sessioni con due sorgenti sonore.

### 1. Installazione

#### 1.1 Software

| Strumento | Versione |
|---|---|
| VS Code + estensione **STM32CubeIDE for Visual Studio Code** | più recente |
| STM32CubeProgrammer | `2.23.0` |
| STM32CubeMX | `6.18.1 + FW_U5 V1.9.0` |
| Python (conda o di sistema) | `≥ 3.10` |

> **NOTA**: CMake e Ninja sono inclusi nell'estensione ST (in `~/Library/Application Support/stm32cube/bundles`), quindi non serve installarli; STM32CubeMX serve solo per i file `.ioc`.

#### 1.2 Ambiente

```bash
# git (Xcode Command Line Tools)
xcode-select --install

# Miniconda per Apple Silicon, in ~/Conda
curl -L -o "$HOME/miniconda-installer.sh" https://repo.anaconda.com/miniconda/Miniconda3-latest-MacOSX-arm64.sh
bash "$HOME/miniconda-installer.sh" -b -p "$HOME/Conda"
rm "$HOME/miniconda-installer.sh"
source "$HOME/Conda/bin/activate"
conda init zsh
exec zsh
conda config --set auto_activate false

# repository e ambiente Python
git clone https://github.com/glfnc/gemmate-stwinbox.git ~/Gemmate/gemmate-stwinbox
cd ~/Gemmate/gemmate-stwinbox
conda env create -f tools/environment.yml
conda activate gemmate

# in alternativa, senza conda:
# python3 -m venv .venv && source .venv/bin/activate && pip install -r tools/requirements.txt
```

> **NOTA**: per usare `code .` dal Terminale, apri VS Code una volta, poi **⇧⌘P → Shell Command: Install 'code' command in PATH**.

#### 1.3 Hardware

- scheda fuori dalla custodia, su un panno, con il microfono **M1** libero;
- sonda STLINK-V3MINIE sul connettore **CN4** (cavo piatto), USB-C della sonda al Mac;
- USB-C della scheda per l'alimentazione.

#### 1.4 Prima compilazione

```bash
cd ~/Gemmate/gemmate-stwinbox/firmware/s07_ADC_mic_DMA_FFT
code .
```

> **NOTA**: in VS Code, finestra **Yes** → preset **Debug** → **⇧⌘P → CMake: Configure** → **CMake: Build**.

### 2. Avvio Rapido

Il monitor `s07_python_monitor_FFT.py` legge solo il firmware con spettro, `firmware/s07_ADC_mic_DMA_FFT/test/main_test.c`. Questo file non fa parte della compilazione: i comandi lo copiano al posto di `main.c`, compilano, caricano la scheda e poi ripristinano `main.c`.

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

- **Tasti**: `r` azzera il Max Hold, `e` esporta la figura (PDF + PNG).
- **RESET** sulla scheda: i grafici ripartono da zero.
- **Dati**: vanno in `tools/s07_python_monitor/data/` e restano fuori da GitHub.

### 3. Sessione di Test S07

`tools/s07_session.sh` esegue i test S07 in un'unica sessione: compila le versioni del firmware, le carica una alla volta, riproduce i suoni di prova, registra e produce tabelle e figure. Una voce (`say` di macOS) dà le istruzioni.

```bash
conda activate gemmate
zsh "$HOME/Gemmate/gemmate-stwinbox/tools/s07_session.sh" full 50     # oppure: trial 50 (versione breve)
```

- **Prima di iniziare**: sonda e scheda collegate, uscita audio di macOS sugli **altoparlanti del Mac** (lo script lo controlla e altrimenti si ferma).
- **Unico intervento manuale**: quando la voce lo chiede, stacca l'USB-C della scheda dal lato del Mac e ricollegalo quando la voce lo dice. Poi la sessione prosegue da sola fino al messaggio finale.
- **Test**: 1, avvio e rumore di fondo; 2, segnali acustici noti; 3, limiti del firmware.
- **Risultati**: in `tools/s07_python_monitor/data/session_<data>_<ora>_<modalità>_mac/` (log, riepilogo, tabelle, figure e CSV di ogni prova). Alla fine lo script ripristina `main.c`.

### 4. Pipeline

```
Aria ─► IMP23ABSU + amplificatore TSV912 (2,75 V da LDO, PE15)
     ─► ADC1 a 14 bit (PC1) a ogni impulso di TIM6 a 200 kHz (quarzo HSE 16 MHz → 128 MHz)
     ─► GPDMA circolare: 2 × 2048 campioni → 1 blocco = 10,24 ms
     ─► S07: media tolta → finestra di Hann → FFT a 2048 punti → 3 bande → una riga ogni 4 blocchi (40,96 ms)
```

S07 ha due versioni del firmware in `firmware/s07_ADC_mic_DMA_FFT/`:

| File | Uscita | Uso |
|---|---|---|
| `Core/Src/main.c` (riferimento) | 3 bande, RMS totale, `lost`/`late`/`clip`, cicli di clock per blocco | test 1 e 3 della sessione |
| `test/main_test.c` (spettro) | 3 bande, 205 barre, frequenza di picco, `U/L` | monitor FFT e test 2 della sessione |

### 5. Visualizzazione

Ogni blocco ha la sua FFT; ogni riga riporta l'energia media di 4 blocchi (metodo di Bartlett), con risoluzione di 97,66 Hz.

- **Pannello a — bande nel tempo:** RMS delle bande Low (blu), Mid (verde) e Ultra (vermiglio) in codici ADC, scala logaritmica, ultimi 16 s.
- **Pannello b — spettro 0–80 kHz:** livello di ognuna delle 205 barre da 390,6 Hz, in **dB re 1 codice** (0 dB = 1, +20 = 10, +40 = 100, +60 = 1000). Nero la finestra corrente, azzurro il massimo (Max Hold). Le linee verticali segnano i confini delle bande.
- **Esempio di riferimento:** un tono a 1 kHz con RMS 100 dà Low = 100 e una barra a +40 dB. Un tono a cavallo di due barre si divide tra le due (ciascuna fino a −3 dB), mentre il valore della banda resta esatto.

**Asse dei tempi:** ogni riga porta `blk`, il numero del blocco dall'avvio. Il monitor calcola `t = blk × 10,24 ms`, cioè il tempo del quarzo della scheda, esatto anche quando si perdono blocchi.

### 6. Uscita Seriale

| Campo | Significato | Valore atteso |
|---|---|---|
| `lost` | blocchi mai letti | 0 |
| `late` | blocchi letti troppo tardi: il DMA li sta già sovrascrivendo | 0 |
| `clip` | campioni a 0 o 16383 (saturazione) | 0 |
| `LOW`, `MID`, `ULTRA` | RMS delle bande 0,1–3,9, 4,0–19,9 e 20,0–80,0 kHz, in codici ADC | — |
| `peak` | frequenza più forte dell'ultimo blocco, a passi di 97,66 Hz | — |
| `U/L` | 20·log10(Ultra / Low): negativo = basse frequenze, positivo = ultrasuoni | — |
| `SPEC` | livelli delle 205 barre, 1 byte per barra in esadecimale: codice = 2 × (dB + 40) | — |
| `blk` | numero del blocco, base dell'asse dei tempi | cresce |

---
