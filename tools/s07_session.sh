#!/bin/zsh
zmodload zsh/datetime
setopt pipefail
[[ -n "$LC_ALL" ]] && export LANG="$LC_ALL" && unset LC_ALL
export LC_NUMERIC=C

MODE="${1:-trial}"
VOLUME="${2:-50}"

R="${0:A:h:h}"
FW="$R/firmware/s07_ADC_mic_DMA_FFT"
MAIN="$FW/Core/Src/main.c"
TEST="$FW/test/main_test.c"
MON="$R/tools/s07_python_monitor"
MON_DWT="$MON/s07_python_monitor_DWT.py"
MON_FFT="$MON/s07_python_monitor_FFT.py"
REPORT="$R/tools/s07_report.py"
ANALYSIS="$R/tools/s07_analysis.py"
SOUNDS_PY="$R/tools/s07_sounds.py"
SOUNDS="$R/tools/sounds"
DATA="$MON/data"
LOCK="$DATA/s07_session.lock"
ELF_NAME="s07_ADC_mic_DMA_FFT.elf"
REF_LABEL="A_N2048_F4_Debug"
B_LABEL="B_N2048_F4_Debug"
BOSE_PATTERN="bose|soundlink"
VOICE="Alice"
FS_HZ=200000
WRAP='import runpy, signal, sys; signal.signal(signal.SIGINT, signal.default_int_handler); sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name="__main__")'

SIGNALS=(
  "S1 tone_1000Hz_-12dBFS 10"
  "S2 square_1000Hz_-12dBFS 10"
  "S3 sweep_100Hz_20000Hz_-12dBFS 15"
  "S4 steps_1000Hz_-42dBFS_0dBFS 16"
  "S5 noise_4500Hz_15000Hz_-18dBFS 10"
)
DIST_CM=(50 100 150 200 250 300 350 400 450 500)
DIST_TXT=("cinquanta centimetri" "un metro" "un metro e mezzo" "due metri"
          "due metri e mezzo" "tre metri" "tre metri e mezzo" "quattro metri"
          "quattro metri e mezzo" "cinque metri")

if [[ "$MODE" == "full" ]]; then
  OFF_SEC=120
  PHASE1=("A2 60" "A3 60" "B 600")
  A1_SEC=60
  S0_SEC=60
  P3_SEC=30
  MOVE_SEC=30
  BOSE_P2="un metro"
  CONFIGS=(A_N0128_F4_Debug A_N0256_F4_Debug A_N0512_F4_Debug
           A_N1024_F4_Debug A_N2048_F4_Debug A_N4096_F4_Debug
           A_N0256_F1_Debug A_N0512_F1_Debug A_N1024_F1_Debug
           A_N2048_F1_Debug
           A_N1024_F4_Release A_N2048_F4_Release A_N4096_F4_Release)
  DISTANCES=(1 2 3 4 5 6 7 8 9 10)
elif [[ "$MODE" == "trial" ]]; then
  OFF_SEC=20
  PHASE1=("A2 15" "B 30")
  A1_SEC=20
  S0_SEC=20
  P3_SEC=10
  MOVE_SEC=15
  BOSE_P2="cinquanta centimetri"
  CONFIGS=(A_N0256_F1_Debug A_N2048_F4_Release)
  DISTANCES=(1 2)
else
  print "usage: s07_session.sh trial|full [VOLUME]"
  exit 1
fi

SES="$DATA/session_$(date +%Y%m%d_%H%M%S)_$MODE"
LOG="$SES/session_log.txt"
BAK="$SES/source/main.c.bak"
mkdir -p "$SES/source" "$SES/elf" "$SES/logs" "$SES/shots"
touch "$SES/source/start"


log() { print -r -- "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }
now() { printf "%.3f" $EPOCHREALTIME; }
secs() { printf "%.1f" $(( $1 )); }
beep() { afplay "$SOUNDS/beep_$1.wav"; }
speak() { log "VOICE: $1"; if [[ -n "$VOICE" ]]; then say -v "$VOICE" "$1"; else say "$1"; fi; }
shot() { screencapture -x "$1/$2.png" 2>/dev/null; }
rst() { STM32_Programmer_CLI -c port=SWD mode=UR -rst > /dev/null 2>&1; }
rows_of() { local n; { n=$(wc -l < "$1"); } 2>/dev/null || n=1; print $(( n - 1 )); }
csv_of() { sed -n "s/^ $1 *: //p" "$2" | head -1; }
sha_of() { shasum -a 256 "$1" | cut -d" " -f1; }
volume_get() { osascript -e "output volume of (get volume settings)" 2>/dev/null; }
volume_set() { osascript -e "set volume output volume $VOLUME without output muted"; }
fail() { log "ERROR: $1"; beep error; speak "Errore. $2"; exit 1; }

audio_out() {
  system_profiler SPAudioDataType 2>/dev/null | awk '
    /^        [^ ].*:$/ { name = $0 }
    /Default Output Device: Yes/ { sub(/^ +/, "", name); sub(/:$/, "", name); print name; exit }'
}

check_audio() {
  local out i
  for i in {1..24}; do
    out=$(audio_out)
    if [[ -z "$out" ]]; then log "AUDIO OUT: not readable (not verified)"; return 0; fi
    if [[ "${out:l}" =~ "$BOSE_PATTERN" ]]; then log "AUDIO OUT: $out"; return 0; fi
    log "AUDIO OUT: $out (not Bose)"
    beep error
    speak "La cassa Bose non è collegata al Mac. Ricollegala."
    sleep 5
  done
  fail "audio output is not the Bose" "Cassa Bose non collegata."
}

restore_main() {
  cmp -s "$MAIN" "$BAK" || cp "$BAK" "$MAIN"
  cmp -s "$MAIN" "$BAK" && [[ "$(sha_of "$MAIN")" == "$SHA" ]]
}

finish() {
  local code=$?
  [[ -n "$FINISHED" ]] && return
  FINISHED=1
  trap - EXIT INT TERM HUP
  [[ -n "$PLAY_PID" ]] && kill $PLAY_PID 2>/dev/null
  [[ -n "$MON_PID" ]] && mon_stop
  if [[ -n "$SHA" ]]; then
    if restore_main; then
      log "MAIN.C: identical to backup (sha256 $SHA)"
      rm -f "$LOCK"
    else
      log "MAIN.C: RESTORE FAILED, backup in $BAK"
    fi
  fi
  if [[ -n "$BUILD_DIRTY" ]]; then
    "$NINJA" -C "$FW/build/Debug" >> "$SES/logs/build_restore.txt" 2>&1
    log "BUILD Debug: rebuilt from restored main.c"
  fi
  if [[ -f "$SES/elf/$REF_LABEL.elf" && "$FLASHED" != "$REF_LABEL" ]]; then
    use_elf "$REF_LABEL"
  fi
  find "$DATA" -maxdepth 1 -name "s07_*.csv" -newer "$SES/source/start" -exec mv {} "$SES/logs/" \; 2>/dev/null
  log "SESSION END (exit $code) --> $SES"
  exit $code
}

mon_start() {
  PYTHONUNBUFFERED=1 python -c "$WRAP" "$1" > "$2" 2>&1 &
  MON_PID=$!
}

mon_stop() {
  local i
  kill -INT $MON_PID 2>/dev/null
  for i in {1..50}; do
    kill -0 $MON_PID 2>/dev/null || break
    sleep 0.1
  done
  kill -TERM $MON_PID 2>/dev/null
  wait $MON_PID 2>/dev/null
  MON_PID=""
}

port_probe() {
  python -c 'import glob, time, serial
port = sorted(glob.glob("/dev/cu.usbmodem*"))[0]
link = serial.Serial(port, 921600, timeout=0.1)
start = time.time()
count = 0
while time.time() - start < 2.0:
    count += len(link.read(4096))
link.close()
print(f"{port}: {count} bytes in 2 s")' 2>&1 | tail -1
}

mon_open() {
  local monitor=$1 console=$2 key="OUTPUT CSV" i k csv
  [[ $monitor == "$MON_FFT" ]] && key="BANDS CSV"
  for i in 1 2 3 4 5; do
    mon_start "$monitor" "$console"
    for k in {1..30}; do
      sleep 0.2
      csv=$(csv_of "$key" "$console")
      if (( $(rows_of "$csv") > 0 )); then
        (( i > 1 )) && log "PORT: data after monitor start $i"
        sleep $(secs "6 - $k * 0.2")
        return 0
      fi
    done
    mon_stop
    log "PORT: no data in 6 s (monitor start $i) | probe $(port_probe)"
    [[ -f "$csv" ]] && mv "$csv" "$SES/logs/"
    csv=$(csv_of "SPECTRUM CSV" "$console")
    [[ -f "$csv" ]] && mv "$csv" "$SES/logs/"
    cp "$console" "$SES/logs/no_data_$(date +%H%M%S)_${console:t}"
    (( i == 4 )) && use_elf "$FLASHED"
    sleep 2
  done
  return 1
}

set_define() {
  sed -i '' -E "s/^(#define $1 +)[0-9]+/\1$2/" "$MAIN"
  [[ $(grep -cE "^#define $1 +$2([^0-9]|$)" "$MAIN") -eq 1 ]]
}

build_variant() {
  local label=$1 parts=(${(s:_:)1})
  if [[ ${parts[1]} == "B" ]]; then
    cp "$TEST" "$MAIN"
  else
    cp "$BAK" "$MAIN"
    set_define BLOCK_SIZE $(( ${parts[2]#N} )) || return 1
    set_define FRAME_BLOCKS ${parts[3]#F} || return 1
  fi
  BUILD_DIRTY=1
  "$NINJA" -C "$FW/build/${parts[4]}" > "$SES/logs/build_$label.txt" 2>&1 || return 1
  cp "$FW/build/${parts[4]}/$ELF_NAME" "$SES/elf/$label.elf"
  log "BUILD $label: OK $(grep -hoE '(RAM|FLASH): +[0-9]+ [KMG]?B' "$SES/logs/build_$label.txt" | tr -s ' ' | paste -sd ' ' -)"
}

configure_release() {
  local cache="$FW/build/Debug/CMakeCache.txt" gcc tc
  [[ -f "$FW/build/Release/build.ninja" ]] && return 0
  [[ -n "$CMAKE" && -f "$cache" ]] || return 1
  gcc=$(grep -m1 -oE '"command": "[^ ]*arm-none-eabi-gcc' "$FW/build/Debug/compile_commands.json" 2>/dev/null | sed 's/"command": "//')
  [[ -x "$gcc" ]] || gcc=$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -path "*/bin/arm-none-eabi-gcc" 2>/dev/null | head -1)
  [[ -x "$gcc" ]] || { log "CONFIGURE Release: arm-none-eabi-gcc not found"; return 1; }
  log "GCC: $gcc"
  tc=$(sed -n 's/^CMAKE_TOOLCHAIN_FILE:[A-Z]*=//p' "$cache")
  rm -rf "$FW/build/Release"
  PATH="${gcc:h}:$PATH" "$CMAKE" -S "$FW" -B "$FW/build/Release" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_MAKE_PROGRAM="$NINJA" \
    ${tc:+-DCMAKE_TOOLCHAIN_FILE=$tc} > "$SES/logs/configure_release.txt" 2>&1 \
    || { log "CONFIGURE Release: $(grep -m1 'Error' -A3 "$SES/logs/configure_release.txt" | tr -s ' \n' ' ')"; return 1; }
}

use_elf() {
  local label=$1 parts=(${(s:_:)1}) i
  for i in 1 2; do
    if STM32_Programmer_CLI -c port=SWD mode=UR -w "$SES/elf/$label.elf" -v -rst \
        > "$SES/logs/flash_$label.txt" 2>&1 \
        && grep -q "Download verified successfully" "$SES/logs/flash_$label.txt"; then
      FLASHED=$label
      CUR_FW=${parts[1]}
      CUR_N=$(( ${parts[2]#N} ))
      CUR_F=${parts[3]#F}
      CUR_BUILD=${parts[4]}
      log "FLASH $label: OK"
      return 0
    fi
    sleep 2
  done
  log "FLASH $label: FAILED"
  return 1
}

session_row() {
  print -r -- "$1,$2,$3,$CUR_FW,$FLASHED,$CUR_N,$CUR_F,$CUR_BUILD,$4,$5,$6,$7,$8,$9,${10},${11},${12},${13},${14}" \
    >> "$SES/session.csv"
}

close_run() {
  local phase=$1 test=$2 start=$3 kind=$4 sound=$5 seconds=$6 distance=$7
  local dir=$8 console=$9 t_reset=${10} t_play=${11} total=${12} attempt=${13}
  local csv_main csv_spec rows expected frame_sec run_status="OK"
  if [[ $kind == "DWT" ]]; then
    csv_main=$(csv_of "OUTPUT CSV" "$console")
    frame_sec=$(( CUR_N * CUR_F / ${FS_HZ}.0 ))
  else
    csv_main=$(csv_of "BANDS CSV" "$console")
    csv_spec=$(csv_of "SPECTRUM CSV" "$console")
    frame_sec=0.04096
  fi
  rows=$(rows_of "$csv_main")
  (( frame_sec < 0.01 )) && frame_sec=0.01
  expected=$(( (total - 2) / frame_sec / 2 ))
  (( rows >= expected && rows > 0 )) || run_status="SHORT"
  [[ -f "$csv_main" ]] && mv "$csv_main" "$dir/" && csv_main="phase$phase/$test/${csv_main:t}"
  [[ -n "$csv_spec" && -f "$csv_spec" ]] && mv "$csv_spec" "$dir/" && csv_spec="phase$phase/$test/${csv_spec:t}"
  session_row "$phase" "$test" "$start" "$sound" "$seconds" "$distance" "$(volume_get)" \
    "$t_reset" "$t_play" "$csv_main" "$csv_spec" "$rows" "$attempt" "$run_status"
  log "RUN $test: $run_status ($rows frames, expected >= ${expected%.*}, attempt $attempt)"
  LAST_CSV="$SES/$csv_main"
  [[ $run_status == "OK" ]]
}

report_run() {
  local phase=$1 test=$2 kind=$3 dir="$SES/phase$1/$2"
  if [[ $kind == "DWT" ]]; then
    python "$REPORT" "$test" "$LAST_CSV" | tee "$dir/${test}_report.txt" | tee -a "$LOG"
  else
    MPLBACKEND=Agg python "$ANALYSIS" run "$SES" "$test" | tee "$dir/${test}_report.txt" | tee -a "$LOG"
  fi
}

run_test() {
  local phase=$1 test=$2 kind=$3 duration=$4 sound=$5 seconds=${6:-0} distance=$7
  local dir="$SES/phase$phase/$test" console t_reset t_play total attempt monitor
  [[ $kind == "DWT" ]] && monitor=$MON_DWT || monitor=$MON_FFT
  mkdir -p "$dir"
  for attempt in 1 2; do
    console="$dir/${test}_monitor_$attempt.txt"
    if ! mon_open "$monitor" "$console"; then
      log "RUN $test: serial port silent after 5 monitor starts"
      continue
    fi
    rst || log "RESET $test: no answer from the probe"
    t_reset=$(now)
    t_play=""
    if [[ -n "$sound" ]]; then
      volume_set
      sleep 7
      t_play=$(now)
      afplay "$SOUNDS/$sound.wav" &
      PLAY_PID=$!
      sleep $(secs "$seconds / 2.0")
      shot "$dir" "${test}_signal"
      wait $PLAY_PID
      PLAY_PID=""
      shot "$dir" "${test}_hold"
      sleep 3
      total=$(( 10 + seconds ))
    else
      sleep 3
      shot "$dir" "${test}_03s"
      sleep $(secs "$duration / 2.0 - 3")
      shot "$dir" "${test}_half"
      sleep $(secs "$duration / 2.0")
      shot "$dir" "${test}_end"
      total=$duration
    fi
    mon_stop
    if close_run "$phase" "$test" "swd" "$kind" "${sound:-silence}" "$seconds" "$distance" \
        "$dir" "$console" "$t_reset" "$t_play" "$total" "$attempt"; then
      report_run "$phase" "$test" "$kind"
      return 0
    fi
    log "RUN $test: retry"
  done
  log "RUN $test: FAILED twice, kept as SHORT in session.csv"
}

run_cold() {
  local dir="$SES/phase1/A1" console csv rows before waited still start="cold" t_reset
  mkdir -p "$dir"
  console="$dir/A1_monitor_1.txt"
  mon_open "$MON_DWT" "$console" || fail "monitor receives no data" "Il monitor non riceve dati."
  csv=$(csv_of "OUTPUT CSV" "$console")
  beep start
  speak "Preparazione completata. Scollega il cavo USB della scheda, dal lato del Mac. Non toccare la sonda."
  waited=0
  still=0
  before=$(rows_of "$csv")
  start="swd"
  while (( waited < 180 )); do
    sleep 1
    (( waited++ ))
    rows=$(rows_of "$csv")
    if (( rows == before )); then (( still++ )); else still=0; before=$rows; fi
    if (( still >= 3 )); then start="cold"; break; fi
    (( waited % 30 == 0 )) && speak "Scollega il cavo USB della scheda."
  done
  if [[ $start == "cold" ]]; then
    log "COLD START: board off detected, waiting $OFF_SEC s"
    speak "Scheda spenta. Aspetta."
    sleep $OFF_SEC
  else
    log "COLD START: NOT CONFIRMED, A1 uses the SWD reset"
  fi
  beep start
  for waited in {1..10}; do
    sleep 1
    beep count
  done
  if [[ $start == "cold" ]]; then
    speak "Ricollega la scheda adesso. Poi resta in silenzio."
    waited=0
    before=$(rows_of "$csv")
    while (( $(rows_of "$csv") == before )); do
      sleep 0.2
      (( waited++ ))
      (( waited % 150 == 0 )) && speak "Ricollega il cavo USB della scheda."
      (( waited > 900 )) && fail "board not reconnected" "La scheda non è stata ricollegata."
    done
    log "COLD START: board on after $(secs "$waited / 5.0") s"
  else
    rst
  fi
  t_reset=$(now)
  sleep 3
  shot "$dir" "A1_03s"
  sleep $(secs "$A1_SEC / 2.0 - 3")
  shot "$dir" "A1_half"
  sleep $(secs "$A1_SEC / 2.0")
  shot "$dir" "A1_end"
  mon_stop
  close_run 1 A1 "$start" DWT silence 0 "" "$dir" "$console" "$t_reset" "" "$A1_SEC" 1 \
    || fail "A1 without data" "Prova A uno senza dati."
  report_run 1 A1 DWT
}


trap finish EXIT
trap 'exit 130' INT TERM HUP

print "phase,test,start,firmware,elf,block_size,frame_blocks,build,signal,signal_sec,distance_m,volume,t_reset,t_play,csv_main,csv_spectrum,rows,attempt,status" \
  > "$SES/session.csv"
log "SESSION $MODE | volume $VOLUME | $SES"

if [[ -f "$LOCK" ]]; then
  OLD_BAK=$(sed -n 1p "$LOCK")
  OLD_SHA=$(sed -n 2p "$LOCK")
  if [[ -f "$OLD_BAK" ]] && ! cmp -s "$MAIN" "$OLD_BAK"; then
    cp "$OLD_BAK" "$MAIN"
    [[ "$(sha_of "$MAIN")" == "$OLD_SHA" ]] || { print "main.c restore failed: $OLD_BAK"; exit 1; }
    log "LOCK: main.c restored from $OLD_BAK"
  fi
  rm -f "$LOCK"
fi

for f in "$MAIN" "$TEST" "$MON_DWT" "$MON_FFT" "$REPORT" "$ANALYSIS" "$SOUNDS_PY"; do
  [[ -f "$f" ]] || { log "ERROR: missing $f"; exit 1; }
done
for c in python STM32_Programmer_CLI afplay say osascript screencapture system_profiler caffeinate shasum git; do
  command -v $c > /dev/null || { log "ERROR: missing command $c"; exit 1; }
done
python -c "import numpy, serial, matplotlib" || { log "ERROR: conda env gemmate not active"; exit 1; }
NINJA="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -name ninja 2>/dev/null | head -1)"
CMAKE="$(find "$HOME/Library/Application Support/stm32cube/bundles" -type f -path "*/bin/cmake" 2>/dev/null | head -1)"
[[ -x "$NINJA" ]] || { log "ERROR: ninja not found"; exit 1; }
log "NINJA: $NINJA"
log "CMAKE: ${CMAKE:-not found}"

cp "$MAIN" "$BAK"
SHA=$(sha_of "$MAIN")
print -l "$BAK" "$SHA" > "$LOCK"
log "MAIN.C: backup $BAK (sha256 $SHA)"
log "MAIN.C: $(grep -hE '^#define (BLOCK_SIZE|FRAME_BLOCKS) ' "$MAIN" | tr -d '\r' | tr -s ' ' | paste -sd ' ' -)"
{
  print "commit: $(git -C "$R" rev-parse HEAD 2>&1)"
  print "main.c sha256: $SHA"
  print "main.c vs HEAD: $(git -C "$R" diff --quiet -- "$MAIN" 2>/dev/null && print clean || print modified)"
  print "\nstatus:"
  git -C "$R" status --porcelain 2>&1
} > "$SES/git.txt"
log "GIT: $(head -1 "$SES/git.txt")"

caffeinate -dims -w $$ &
python "$SOUNDS_PY" > "$SES/logs/sounds.txt" 2>&1 || fail "sound generation" "Suoni non generati."
volume_set
log "VOLUME: set $VOLUME, read $(volume_get)"
say -v '?' 2>/dev/null | grep -q "^$VOICE " || { log "VOICE: $VOICE not installed, system voice"; VOICE=""; }
check_audio
beep measure
STM32_Programmer_CLI -c port=SWD mode=UR > "$SES/logs/probe.txt" 2>&1
grep -q "Device ID" "$SES/logs/probe.txt" || fail "probe or board not answering" "Sonda o scheda non risponde."
log "PROBE: $(grep -m1 'Device ID' "$SES/logs/probe.txt" | tr -s ' ')"
ls /dev/cu.usbmodem* > /dev/null 2>&1 || fail "serial port not found" "Porta seriale non trovata."
shot "$SES/shots" "screen_test"
[[ -s "$SES/shots/screen_test.png" ]] && log "SCREENSHOT: OK" || log "SCREENSHOT: FAILED (permission?)"

log "BUILD: start"
speak "Compilazione in corso. Attendi."
BUILDS=("$B_LABEL" "$REF_LABEL" ${CONFIGS:#$REF_LABEL})
RELEASE_OK=1
if (( ${BUILDS[(I)*_Release]} )); then
  configure_release && log "CONFIGURE Release: OK" || { RELEASE_OK=0; log "CONFIGURE Release: FAILED, Release configs skipped"; }
fi
for label in $BUILDS; do
  [[ $label == *_Release && $RELEASE_OK == 0 ]] && continue
  build_variant "$label" || fail "build $label (see $SES/logs/build_$label.txt)" "Compilazione fallita."
done
for b in Debug Release; do
  [[ -f "$FW/build/$b/compile_commands.json" ]] || continue
  log "FLAGS $b:$(grep -m1 -A3 'Core/Src/main.c' "$FW/build/$b/compile_commands.json" | grep -oE ' -O[0-9sgz]*' | sort -u | tr -d '\n')"
done
restore_main || fail "main.c not restored" "Ripristino di main punto c fallito."
log "MAIN.C: restored and verified (cmp + sha256 $SHA)"
"$NINJA" -C "$FW/build/Debug" > "$SES/logs/build_restore.txt" 2>&1 || fail "rebuild of restored main.c" "Compilazione finale fallita."
BUILD_DIRTY=""
log "MAIN.C vs HEAD: $(git -C "$R" diff --quiet -- "$MAIN" 2>/dev/null && print clean || print modified) (start: $(sed -n 3p "$SES/git.txt" | cut -d' ' -f4))"
use_elf "$REF_LABEL" || fail "flash $REF_LABEL" "Caricamento fallito."

log "PHASE 1"
run_cold
for item in $PHASE1; do
  parts=(${=item})
  run_test 1 ${parts[1]} DWT ${parts[2]}
done

log "PHASE 2"
check_audio
use_elf "$B_LABEL" || fail "flash $B_LABEL" "Caricamento fallito."
speak "Fase due. La cassa resta a $BOSE_P2 dalla scheda."
run_test 2 S0 FFT $S0_SEC
for item in $SIGNALS; do
  parts=(${=item})
  beep measure
  run_test 2 ${parts[1]} FFT 0 ${parts[2]} ${parts[3]}
done

log "PHASE 3"
speak "Fase tre. Limiti del firmware. Resta in silenzio."
for label in $CONFIGS; do
  [[ -f "$SES/elf/$label.elf" ]] || { log "SKIP $label: no firmware"; continue; }
  use_elf "$label" || { log "SKIP $label: flash failed"; continue; }
  run_test 3 "$label" DWT $P3_SEC
done

log "PHASE 4"
check_audio
use_elf "$B_LABEL" || fail "flash $B_LABEL" "Caricamento fallito."
speak "Fase quattro. Distanza."
for i in $DISTANCES; do
  beep move
  speak "Sposta la cassa a ${DIST_TXT[$i]}."
  sleep $MOVE_SEC
  beep measure
  speak "Misura a ${DIST_TXT[$i]}. Silenzio."
  run_test 4 "D$(printf %03d ${DIST_CM[$i]})" FFT 0 noise_4500Hz_15000Hz_-18dBFS 10 \
    $(printf "%.1f" $(( ${DIST_CM[$i]} / 100.0 )))
  beep done
done
speak "Misure completate. Analisi in corso."

use_elf "$REF_LABEL"
mon_open "$MON_DWT" "$SES/logs/reference_check.txt"
rst
sleep 3
mon_stop
CHECK_CSV=$(csv_of "OUTPUT CSV" "$SES/logs/reference_check.txt")
[[ -f "$CHECK_CSV" ]] && mv "$CHECK_CSV" "$SES/logs/"
grep -q "BLOCK 2048 | FRAME 4 |" "$SES/logs/reference_check.txt" \
  && log "REFERENCE CHECK: board prints BLOCK 2048 | FRAME 4" \
  || log "REFERENCE CHECK: FAILED, see $SES/logs/reference_check.txt"

MPLBACKEND=Agg python "$ANALYSIS" session "$SES" | tee "$SES/session_summary.txt" | tee -a "$LOG"
beep done
speak "Esperimento completato."
open "$SES" 2>/dev/null
