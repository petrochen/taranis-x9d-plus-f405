#!/usr/bin/env bash
# Report the result of tools/build.sh: a pre-release with the files (when the build passed) and one issue assigned
# to the repository owner, which is how the owner gets notified. Called by .github/workflows/watch-edgetx.yml.
#
#   tools/ci-publish.sh <edgetx tag> <exit code of build.sh> <output dir>
#
# DRY_RUN=1 prints the issue instead of creating anything. Needs gh, authenticated through GH_TOKEN.
set -euo pipefail

TAG="${1:?tag}"; RC="${2:?build exit code}"; OUT="${3:?output dir}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
SLUG="${GITHUB_REPOSITORY:-petrochen/taranis-x9d-plus-f405}"
OWNER="${GITHUB_REPOSITORY_OWNER:-${SLUG%%/*}}"
RUN_URL="${GITHUB_SERVER_URL:-https://github.com}/$SLUG/actions/runs/${GITHUB_RUN_ID:-0}"
DOC="https://github.com/$SLUG/blob/main/AGENTS.md"
REL="edgetx-$TAG-f405"
SRC="${WORK:-$REPO/work}/edgetx-$TAG"
LABEL="edgetx-watch"
PRE=""
case "$TAG" in *-*) PRE=" (pre-release of EdgeTX)" ;; esac

case "$RC" in
  0) TITLE="EdgeTX $TAG: F405 build ready, not tested on the radio" ;;
  2) TITLE="EdgeTX $TAG: source checks failed, the F405 build needs porting" ;;
  3) TITLE="EdgeTX $TAG: the F405 patch does not apply" ;;
  4) TITLE="EdgeTX $TAG: the F405 build does not compile" ;;
  5) TITLE="EdgeTX $TAG: the F405 image failed its checks" ;;
  *) TITLE="EdgeTX $TAG: the F405 build script failed" ;;
esac

block() { # <heading> <file>
  [ -s "$2" ] || return 0
  printf '\n### %s\n\n```text\n' "$1"
  head -c 12000 "$2"
  printf '\n```\n'
}

BODY="$(mktemp)"
{
  echo "Upstream published [EdgeTX $TAG](https://github.com/EdgeTX/edgetx/releases/tag/$TAG)$PRE."
  echo "The scheduled workflow tried to build it for the X9D+ 2014 board with the STM32F405: [run]($RUN_URL)."
  echo
  if [ "$RC" = 0 ]; then
    echo "**Result: built, file checks passed.** Files: [release $REL](https://github.com/$SLUG/releases/tag/$REL),"
    echo "marked as a pre-release because nobody has run it on the radio."
    echo
    echo "Before flashing:"
    echo
    echo "1. Read the upstream release notes and the diff summary below for anything that touches this radio."
    echo "2. Follow [Update order]($DOC#update-order-on-the-radio): SD card backup, firmware through the bootloader,"
    echo "   then bootloader, SD card pack, scripts, and the checks listed there."
    echo "3. Record the result: copy the files and their SHA256SUMS into \`firmware/\`, add a row to the build log"
    echo "   in AGENTS.md, clear the pre-release flag on the release, close this issue."
  else
    echo "**Result: no usable build** (tools/build.sh exit code $RC). Nothing was published."
    echo
    echo "What to do: [Porting to a new EdgeTX tag]($DOC#porting-to-a-new-edgetx-tag). When the patch or the"
    echo "scripts are fixed, run the workflow by hand for this tag (\`gh workflow run watch-edgetx.yml -f tag=$TAG\`)."
    echo "The radio keeps working on the version it has; nothing forces this update."
  fi
  block "Build" "$OUT/build-info.txt"
  block "Source checks (tools/check-source.py)" "$OUT/check-source.txt"
  for f in "$OUT"/check-image-*.txt; do block "Image checks: $(basename "$f" .txt)" "$f"; done
  if [ "$RC" = 4 ]; then
    for f in "$OUT"/build-*.log; do tail -60 "$f" > "$f.tail"; block "End of $(basename "$f")" "$f.tail"; done
  fi
  if [ -d "$SRC/.git" ] && "$REPO/tools/upstream-diff.sh" "$SRC" > "$OUT/upstream-diff.txt" 2>&1; then
    block "Upstream changes since the last ported tag (tools/upstream-diff.sh)" "$OUT/upstream-diff.txt"
  fi
} > "$BODY"

if [ "${DRY_RUN:-0}" = 1 ]; then
  echo "TITLE: $TITLE"; cat "$BODY"; exit 0
fi

if [ "$RC" = 0 ]; then
  NOTES="$(mktemp)"
  {
    echo "Automated build of EdgeTX $TAG for the FrSky X9D+ 2014 board (X9D_MAIN PLUS REV0.3) with an STM32F405VG"
    echo "fitted instead of the STM32F205. **Not tested on the radio.** Do not flash it into a stock X9D+."
    echo
    echo "Source: upstream tag $TAG plus the patch attached here (GPL-2.0, same as EdgeTX)."
    echo "\`-lcdslow\` is a fallback with the LCD SPI clock halved; use the main file unless the screen shows garbage."
    block "Build" "$OUT/build-info.txt"
    block "SHA256" "$OUT/SHA256SUMS"
  } > "$NOTES"
  gh release create "$REL" --repo "$SLUG" --prerelease --title "EdgeTX $TAG for X9D+ / STM32F405 (untested)" \
    --notes-file "$NOTES" "$OUT"/x9dp-f405-*.bin "$OUT"/*.patch "$OUT/SHA256SUMS" "$OUT/build-info.txt"
fi

gh label create "$LABEL" --repo "$SLUG" --color 0e8a16 --description "Opened by the EdgeTX release watcher" --force
gh issue create --repo "$SLUG" --title "$TITLE" --body-file "$BODY" --label "$LABEL" --assignee "$OWNER"
