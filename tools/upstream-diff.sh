#!/usr/bin/env bash
# Show what upstream changed between the last ported EdgeTX tag and the tree you are about to build, limited to
# the files this build depends on. Read the output before trusting a new build.
#
#   tools/upstream-diff.sh <edgetx source dir> [base tag] [--full]
#
# base tag: default is the version of the newest firmware/x9dp-f405-*.bin in this repository (v2.12.6 today).
# --full prints the diff itself instead of the summary.
set -euo pipefail

SRC="${1:?usage: tools/upstream-diff.sh <edgetx source dir> [base tag] [--full]}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
BASE=""
FULL=0
for a in "${@:2}"; do
  if [ "$a" = "--full" ]; then FULL=1; else BASE="$a"; fi
done
if [ -z "$BASE" ]; then
  BASE="v$(ls "$REPO"/firmware/x9dp-f405-*.bin | sed -n 's/.*x9dp-f405-\([0-9][0-9.]*[0-9]\)-.*/\1/p' | sort -V | tail -1)"
fi

# Everything the patch touches, everything tools/check-source.py reads, and the code that talks to the hardware
# changed by the mod (CRSF on the external module port, storage of models and radio settings).
PATHS=(
  radio/src/targets/taranis
  radio/src/targets/common/arm/stm32
  radio/src/boards/generic_stm32
  radio/src/bootloader
  radio/src/io/bootloader_flash.cpp
  radio/src/edgetx.cpp
  radio/src/telemetry/crossfire.h
  radio/src/telemetry/crossfire.cpp
  radio/src/pulses
  radio/src/storage
  radio/src/CMakeLists.txt
  CMakeLists.txt
  tools/build-gh.sh
  tools/build-common.sh
  .github/workflows/build_fw.yml
)

git -C "$SRC" fetch -q --depth 1 origin "refs/tags/$BASE:refs/tags/$BASE"
echo "upstream changes $BASE -> $(git -C "$SRC" rev-parse --short HEAD) in the files this build depends on"
if [ "$FULL" = 1 ]; then
  git -C "$SRC" --no-pager diff "$BASE" HEAD -- "${PATHS[@]}"
else
  git -C "$SRC" --no-pager diff --stat=110 "$BASE" HEAD -- "${PATHS[@]}"
fi
