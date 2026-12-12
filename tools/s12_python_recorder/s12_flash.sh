#!/bin/bash
# ===========================================================================
# Copyright (c) 2026 Gemmate Technologies
# Author: Francesco Giuseppe Gillio
# ===========================================================================
# NOTE: bash s12_flash.sh -> write s12_firmware.hex on the STWIN.box over
#       SWD (STLINK), verify it, reset the board by software; no build,
#       no hand on the board

set -u
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
HEX="$SCRIPT_DIR/s12_firmware.hex"
LOG="${TMPDIR:-/tmp}/s12_flash_$$.log"

if [ ! -f "$HEX" ]; then
  echo "flash | FAIL | no file $HEX"
  exit 1
fi

# NOTE: programmer from the PATH, else from the ST folders of /Applications
CLI="$(command -v STM32_Programmer_CLI)"
if [ -z "$CLI" ]; then
  CLI="$(find /Applications/ST* -name STM32_Programmer_CLI -type f \
         2>/dev/null | head -1)"
fi
if [ -z "$CLI" ]; then
  echo "flash | FAIL | no STM32_Programmer_CLI: install STM32CubeProgrammer"
  exit 1
fi

echo "flash | file $(basename "$HEX")" \
     "| sha256 $(shasum -a 256 "$HEX" | cut -c1-16)"
echo "flash | tool $CLI"

# NOTE: the first call after a while often finds no probe -> one more try
for TRY in 1 2; do
  "$CLI" -c port=SWD mode=UR -w "$HEX" -v -rst > "$LOG" 2>&1
  if grep -q "Download verified successfully" "$LOG"; then
    echo "flash | ok | verified | board reset -> S12 runs"
    rm -f "$LOG"
    exit 0
  fi
  if [ "$TRY" = 1 ] && grep -q "No debug probe detected" "$LOG"; then
    echo "flash | no probe | new try in 2 s"
    sleep 2
  else
    break
  fi
done

echo "flash | FAIL | last lines of the log:"
tail -15 "$LOG"
if grep -q "No debug probe detected" "$LOG"; then
  echo "flash | hint | STLINK absent: check the USB cable, then run again"
fi
exit 1
