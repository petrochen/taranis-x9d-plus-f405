#!/usr/bin/env bash
# Build EdgeTX for the FrSky X9D+ (2014 board, X9D_MAIN PLUS REV0.3) with an STM32F405VG fitted.
#
#   tools/build.sh <edgetx tag or branch> [output dir]      e.g. tools/build.sh v2.12.6
#
# Steps: clone the tag, check the source tree (tools/check-source.py), apply the newest patch from firmware/ that
# fits, build the main and the -lcdslow variant in the container upstream CI uses, check both images
# (tools/check-image.py), write SHA256SUMS and build-info.txt.
# Needs git, python3 and docker. Works the same on macOS (Docker Desktop, x86 emulation) and on Linux CI.
#
# Environment:
#   WORK=<dir>     where the source tree goes (default: ./work); an existing tree for the tag is reset and reused
#   PATCH=<file>   use this patch instead of looking through firmware/x9dp-f4-*.patch
#   IMAGE=<image>  build container (default: the one named in the tag's .github/workflows/build_fw.yml)
#   FORCE=1        go on although check-source.py reported a FAIL
#   VARIANTS="main lcdslow"   which variants to build
#
# Exit codes: 0 built and checked, 2 source check failed, 3 no patch applies, 4 compile failed,
#             5 image check failed, 1 anything else.
set -euo pipefail

REF="${1:?usage: tools/build.sh <edgetx tag or branch> [output dir]}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${2:-$REPO/out}"
WORK="${WORK:-$REPO/work}"
SRC="$WORK/edgetx-$REF"
VARIANTS="${VARIANTS:-main lcdslow}"
UPSTREAM="https://github.com/EdgeTX/edgetx.git"

say() { printf '\n== %s\n' "$*"; }
sha256() { if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }

mkdir -p "$OUT" "$WORK"
OUT="$(cd "$OUT" && pwd)"

say "source: $REF"
if [ -d "$SRC/.git" ]; then
  git -C "$SRC" reset -q --hard
  rm -f "$SRC"/x9dp-*.bin
else
  git clone -q --depth 1 --branch "$REF" --recurse-submodules --shallow-submodules "$UPSTREAM" "$SRC"
fi
COMMIT="$(git -C "$SRC" rev-parse HEAD)"
SHORT="$(git -C "$SRC" rev-parse --short=7 HEAD)"
if git -C "$SRC" describe --exact-match --tags HEAD >/dev/null 2>&1; then GH_REF="refs/tags/$REF"; else GH_REF="refs/heads/$REF"; fi
VER="$(sed -nE 's/^set\(VERSION_(MAJOR|MINOR|REVISION) "(.*)"\)/\2/p' "$SRC/CMakeLists.txt" | paste -sd. -)"
[ -n "$VER" ] || { echo "cannot read the version from CMakeLists.txt"; exit 1; }
NAME="x9dp-f405-${REF#v}-$SHORT"
echo "commit $COMMIT, version $VER, output name $NAME"

say "source checks"
if ! python3 "$REPO/tools/check-source.py" "$SRC" | tee "$OUT/check-source.txt"; then
  if [ "${FORCE:-0}" != 1 ]; then
    echo "check-source.py reported a FAIL: read AGENTS.md, 'Porting to a new EdgeTX tag'. FORCE=1 overrides."
    exit 2
  fi
fi

say "patch"
USED=""
if [ -n "${PATCH:-}" ]; then CANDIDATES="$PATCH"; else
  CANDIDATES="$(ls "$REPO"/firmware/x9dp-f4-*.patch | sort -rV)"
fi
for p in $CANDIDATES; do
  if git -C "$SRC" apply --check "$p" 2>/dev/null; then USED="$p"; break; fi
  echo "does not apply: $(basename "$p")"
done
if [ -z "$USED" ]; then
  echo "No patch applies to $REF. Redo the patch by hand (AGENTS.md, 'What the patch does') and save the"
  echo "result as firmware/x9dp-f4-${REF#v}.patch (git -C $SRC diff > ...)."
  exit 3
fi
git -C "$SRC" apply "$USED"
echo "applied $(basename "$USED")"
git -C "$SRC" diff --stat

IMAGE="${IMAGE:-$(grep -o 'ghcr\.io/edgetx/edgetx-dev:[A-Za-z0-9._-]*' "$SRC/.github/workflows/build_fw.yml" | head -1)}"
[ -n "$IMAGE" ] || { echo "cannot tell the build container, pass IMAGE=..."; exit 1; }
docker pull -q --platform linux/amd64 "$IMAGE" >/dev/null
DIGEST="$(docker image inspect --format '{{index .RepoDigests 0}}' "$IMAGE" 2>/dev/null || echo unknown)"

build() { # <variant> <cmake options>
  local variant="$1" opts="$2" log="$OUT/build-$1.log" dst
  if [ "$variant" = main ]; then dst="$OUT/$NAME.bin"; else dst="$OUT/$NAME-$variant.bin"; fi
  say "build $variant: $opts ($IMAGE)"
  rm -f "$SRC"/x9dp-*.bin
  if ! docker run --rm --platform linux/amd64 -v "$SRC":/src -w /src \
      -e FLAVOR=x9dp -e EXTRA_OPTIONS="$opts" -e GITHUB_REF="$GH_REF" \
      "$IMAGE" ./tools/build-gh.sh >"$log" 2>&1; then
    tail -40 "$log"
    echo "compile failed, full log: $log"
    exit 4
  fi
  cp "$SRC"/x9dp-*.bin "$dst"
  if [ "$variant" = main ]; then # build/arm-none-eabi in 2.12, build/ci-firmware/arm-none-eabi in 3.0
    elf="$(find "$SRC/build" -name firmware.elf -path '*arm-none-eabi*' 2>/dev/null | head -1)"
    if [ -n "$elf" ]; then cp "$elf" "$OUT/$NAME.elf"; fi
  fi
  grep -E '^ +(Flash|CCRAM|SRAM1):' "$log" || true
}

for v in $VARIANTS; do
  case "$v" in
    main) build main "-DX9DP_F4=ON" ;;
    lcdslow) build lcdslow "-DX9DP_F4=ON -DX9DP_F4_LCD_SLOW=ON" ;;
    *) echo "unknown variant $v"; exit 1 ;;
  esac
done

say "image checks"
RC=0
for f in "$OUT/$NAME".bin "$OUT/$NAME"-*.bin; do
  [ -f "$f" ] || continue
  CMP=()
  if [ "$f" != "$OUT/$NAME.bin" ] && [ -f "$OUT/$NAME.bin" ]; then CMP=(--compare "$OUT/$NAME.bin"); fi
  python3 "$REPO/tools/check-image.py" "$f" --version "$VER" ${CMP[@]+"${CMP[@]}"} | tee "$OUT/check-image-$(basename "$f" .bin).txt" || RC=5
done

cp "$USED" "$OUT/"
(cd "$OUT" && sha256 "$NAME"*.bin "$(basename "$USED")" > SHA256SUMS && cat SHA256SUMS)
cat > "$OUT/build-info.txt" <<EOF
edgetx ref:      $REF
edgetx commit:   $COMMIT
edgetx version:  $VER
patch:           $(basename "$USED")
build container: $IMAGE
container id:    $DIGEST
cmake options:   -DPCB=X9D+ -DX9DP_F4=ON (main), plus -DX9DP_F4_LCD_SLOW=ON (lcdslow)
built:           $(date -u +%Y-%m-%dT%H:%M:%SZ) on $(uname -sm)
hardware test:   none, file checks only
EOF
say "done: $OUT"
exit $RC
