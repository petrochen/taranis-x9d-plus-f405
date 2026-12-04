# Notes for an agent maintaining the firmware of this radio

You are asked to move this radio to a newer EdgeTX version, to rebuild the current one, or to walk the owner
through an update. Read this file first: it is meant to be complete, so you do not have to rediscover
anything.

The owner wants facts. Every statement here carries one of these tags, and yours should too:

- **[measured]** seen on this board or in this repository's files with a tool, by the agent who wrote the
  line;
- **[source]** read in the EdgeTX v2.12.6 source tree (commit `d218bfe`), file named;
- **[report]** told by the owner, or by the agent that sat at the computer with the ST-Link and the radio's
  USB cable on 2026-12-04;
- **[docs]** from EdgeTX, ExpressLRS or GitHub documentation, not checked against code or hardware;
- **[not verified]** nobody checked.

Contents: [hardware](#the-hardware-you-are-building-for), [repository](#what-is-in-this-repository),
[patch](#what-the-patch-does), [build](#building), [porting](#porting-to-a-new-edgetx-tag),
[breaking changes](#breaking-changes-to-look-for), [update order](#update-order-on-the-radio),
[automatic builds](#automatic-builds), [rules](#flashing-rules),
[decided](#things-already-decided-do-not-reopen-without-a-reason), [build log](#build-log),
[EdgeTX 3.0](#edgetx-30), [open items](#open-items-2026-12-04).

## The hardware you are building for

- FrSky Taranis X9D Plus, pre-2019, board `X9D_MAIN PLUS REV0.3`. EdgeTX target: `x9d+` (`FLAVOR=x9dp`,
  `PCB=X9D+`, the 2014 branch, **not** `x9dp2019`, which has a different pinout).
- MCU: **STM32F405VGT6** instead of the stock STM32F205. Device ID `0x413` (`DBGMCU_IDCODE = 0x10076413`), 1
  MB flash, 12 MHz external oscillator **[measured]** over SWD.
- No official EdgeTX binary fits this radio. The official `x9dp` build is for F2 and stops at "Wrong MCU"
  **[measured]** with 2.11.9. Upstream publishes no `x9dp` binary for 2.12 at all: `fw.json` and the CI matrix
  list only `x9dp2019` **[source]**, although the target still compiles.
- Hardware changes that touch firmware behaviour:
  - S.Port receive path: Q9 and R82 replaced by an SN74LVC1G14, R80 = 100 kΩ, to allow CRSF above 400k on the
    external module. As-built photos are in the README, section 3. Bench result 2026-12-04: CRSF at 1.87M,
    F1000, ELRS Lua counter 0/1001 **[report]**. If telemetry or CRSF fails after an update, compare with the
    previous firmware before blaming the build: this part is hardware.
  - Two toggle switches replaced by momentary push buttons. This is a radio setting (HARDWARE page), not a
    build option. Which positions: not documented, ask the owner.
- Not changed: module-bay power switch, audio amplifier, AUX port.

## What is in this repository

| Path                                        | What                                                                                                 |
| ------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| `firmware/x9dp-f4-<version>.patch`          | the patch for that EdgeTX version; `tools/build.sh` uses the newest one that applies                 |
| `firmware/x9dp-f405-<version>-<commit>.bin` | builds that ran on the radio; `-lcdslow` is the display fallback; checksums in `firmware/SHA256SUMS` |
| `tools/build.sh`                            | one command: clone a tag, check it, patch it, build both variants, check the images                  |
| `tools/check-source.py`                     | 19 checks of an EdgeTX tree (21 for 3.0) for everything this build relies on                         |
| `tools/check-image.py`                      | checks of a built `.bin`, the same tests the bootloader and the firmware apply                       |
| `tools/upstream-diff.sh`                    | what upstream changed since the last ported tag in the files that matter here                        |
| `tools/ci-publish.sh`                       | turns a build result into a pre-release and an issue (used by the workflow)                          |
| `.github/workflows/watch-edgetx.yml`        | daily check for a new EdgeTX release, see [Automatic builds](#automatic-builds)                      |
| `README.md`, `images/`                      | the hardware work: MCU swap, S.Port mod, photos, sources                                             |

Releases named `edgetx-<tag>-f405` hold automated builds. A release marked "pre-release" has not been run on
the radio. Files in `firmware/` have.

## What the patch does

`firmware/x9dp-f4-2.12.6.patch` touches two files:

1. `radio/src/targets/taranis/CMakeLists.txt`, in the `PCB STREQUAL X9D+` branch for the 2014 revision: option
   `X9DP_F4` sets `CPU_TYPE_FULL` to `STM32F407xG` instead of `STM32F205xE`; option `X9DP_F4_LCD_SLOW` adds a
   define.
2. `radio/src/targets/taranis/hal.h`: with `X9DP_F4_LCD_SLOW`, `LCD_SPI_PRESCALER` is `SPI_CR1_BR_0` (10.5
   MHz) instead of `0` (21 MHz on F4).

In 2.12.6 everything else follows from `CPU_TYPE_FULL` **[source]**:

| What                | Where (v2.12.6)                                                            | Value for `STM32F407xG`                                                              |
| ------------------- | -------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| CPU family, defines | `targets/taranis/CMakeLists.txt`, the `CPU_TYPE_FULL` chain near line 540  | `CPU_TYPE STM32F4`, `-DSTM32F40_41xxx -DSTM32F407xx -DSTM32F407xG`                   |
| Flash size          | same place; `targets/taranis/board.h`                                      | `TARGET_FLASH_SIZE 1M`, `FLASHSIZE 0x100000`                                         |
| Core flags, vectors | `targets/common/arm/stm32/f4/CMakeLists.txt`                               | `cortex-m4`, `-mfloat-abi=hard -mfpu=fpv4-sp-d16`, `vectors_stm32f407xx.c`           |
| Clock               | `targets/common/arm/stm32/f4/system_clock.c`; `HSE_VALUE` in taranis CMake | PLL_M 12, PLL_N 336, PLL_Q 7, flash latency 5: 168 MHz from 12 MHz; APB1 /4, APB2 /2 |
| Bus frequencies     | top of `targets/taranis/hal.h`                                             | `CPU_FREQ 168000000`, `PERI1_FREQUENCY 42000000`, `PERI2_FREQUENCY 84000000`         |
| Memory layout       | `boards/generic_stm32/linker/stm32f40x/`                                   | flash from `0x08000000`, SRAM 128K, CCM 64K at `0x10000000`, stack at the end of CCM |
| Bootloader size     | linker layout and `board.h`                                                | `0x8000`; firmware starts at `0x08008000`                                            |
| MCU check           | `edgetx.cpp`, `checkValidMCU()`                                            | expects device ID `0x413`, otherwise the "Wrong MCU" screen                          |
| Backup RAM          | taranis CMake, after the chain                                             | `RTC_BACKUP_RAM YES`                                                                 |
| CRSF baud limit     | `telemetry/crossfire.h`, `storage/storage_common.cpp`                      | external module limited to 3.75M on F4 (5.25M is stored down to 3.75M)               |
| Other F4-only code  | `lua/custom_allocator.cpp`, `stm32_serial_driver.cpp`, `diskio_sdio.cpp`   | Lua heap in CCM; CCM buffers are not used for DMA                                    |
| Trainer mode        | `gui/gui_common.cpp`                                                       | "SBUS trainer inverted" on the AUX UART is not offered on F4                         |

Values read back from the running chip over SWD on the bare board **[measured]**: `RCC_PLLCFGR = 0x2740540C`,
`RCC_CFGR = 0x940A`, `FLASH_ACR = 0x705`, FPU enabled, `VTOR = 0x08008000`, no faults, 168.0 MHz by the cycle
counter.

That the patch is this small is a property of 2.12, not a promise. Check it for every new version. EdgeTX 3.0
already needs a third change.

`firmware/x9dp-f4-3.0.0-rc1.patch` touches three files:

1. `radio/src/targets/taranis/CMakeLists.txt`: same place, `CPU_TYPE_FULL STM32F407xG` and `-DX9DP_F4`. The
   option `X9DP_F4` is now mandatory: configuring without it stops with an error, because of point 2.
2. `radio/src/boards/hw_defs/x9d+.json`: in 3.0 the pins and settings of a radio are generated from this file
   at build time (`radio/util/hw_defs/`, `hal_settings.h`). Its `timers` section becomes `CPU_FREQ`,
   `PERI1_FREQUENCY` and `PERI2_FREQUENCY`, and upstream has the F2 values there (120/30/60 MHz). The patch
   sets 168/42/84 MHz and the CPU fields (`STM32F407xG`, `STM32F4`). The file is edited in place, so a build
   of this tree for a stock F2 radio would get wrong values: hence the mandatory option.
3. `radio/src/targets/taranis/hal.h`: the `-lcdslow` prescaler as before, and an `#error` if an `X9DP_F4`
   build sees bus frequencies other than 168/42/84 MHz. If upstream ever moves these values again, the build
   stops instead of producing a radio whose UARTs and timers run 40% off.

## Building

One command, the same locally and in CI. Needs `git`, `python3` and Docker (on an Apple Silicon Mac the
container runs under x86 emulation; two variants take about five minutes including the clone **[measured]**):

```bash
tools/build.sh v2.12.6
```

It leaves in `out/`: `x9dp-f405-<version>-<commit>.bin`, `...-lcdslow.bin`, `.elf` of the main build, the
patch used, `SHA256SUMS`, `build-info.txt`, the build logs and the check reports. The source tree stays in
`work/`. Exit codes: 0 built and checked, 2 source check failed, 3 no patch applies, 4 compile failed, 5 image
check failed. Environment variables are listed at the top of the script.

What the script does, so you can do it by hand when it breaks:

```bash
git clone --depth 1 --branch v2.12.6 --recurse-submodules --shallow-submodules https://github.com/EdgeTX/edgetx.git
python3 tools/check-source.py edgetx
git -C edgetx apply "$PWD/firmware/x9dp-f4-2.12.6.patch"
docker run --rm --platform linux/amd64 -v "$PWD/edgetx":/src -w /src \
  -e FLAVOR=x9dp -e EXTRA_OPTIONS="-DX9DP_F4=ON" -e GITHUB_REF=refs/tags/v2.12.6 \
  ghcr.io/edgetx/edgetx-dev:2.12 ./tools/build-gh.sh
python3 tools/check-image.py edgetx/x9dp-d218bfe.bin --version 2.12.6
```

Facts about the upstream build script, `tools/build-gh.sh` **[source]**:

- `FLAVOR=x9dp` is mapped to `-DPCB=X9D+` in `tools/build-common.sh`. `x9dp2019` is a different line; do not
  use it.
- `EXTRA_OPTIONS` is appended to the cmake options. The fallback build adds `-DX9DP_F4_LCD_SLOW=ON`.
- `GITHUB_REF=refs/tags/<tag>` makes the version string clean (`2.12.6`); without it the build is labelled
  `-selfbuild`.
- It wipes `build/`, builds the targets `arm-none-eabi-configure` and `firmware-size`, and leaves
  `<flavour>-<short commit>.bin` in the source root. The `.bin` contains the bootloader and the firmware.
- The container image is the one upstream CI uses for that tag: read it from `.github/workflows/build_fw.yml`
  (`ghcr.io/edgetx/edgetx-dev:2.12` for 2.12, `:latest` in 3.0.0-rc1). `tools/build.sh` does this for you.

A rebuild of the same tag with the same image is byte-identical to the published file except for the build
time string (6 bytes near offset `0x76994`: `DATE : 2026-12-04 17:01:52`) **[measured]** on 2026-12-04. So a
checksum that differs from `SHA256SUMS` after a rebuild is expected;
`tools/check-image.py <new> --compare <old>` shows how many bytes differ. The main and the `-lcdslow` build
differ in 4 or 5 bytes **[measured]**.

Reference values for 2.12.6 **[measured]**: 516160 bytes; flash 504.05 KB of 1024, CCM 41.27 KB of 64, SRAM
19.47 KB of 112; compile flags
`-mcpu=cortex-m4 -mfpu=fpv4-sp-d16 -mfloat-abi=hard -DSTM32F407xx -DSTM32F407xG -DHSE_VALUE=12000000 -DRTC_BACKUP_RAM -DUSBJ_EX`
(in `build/arm-none-eabi/compile_commands.json`).

## Porting to a new EdgeTX tag

1. **Read the upstream release notes** for the new tag and every tag skipped since the last row of the
   [build log](#build-log). Look for the items under [Breaking changes](#breaking-changes-to-look-for).
2. **Run `tools/build.sh <tag>`.** What the exit code means:
   - 0: built, both images passed. Go to step 4. A pass means the assumptions listed below still hold; it does
     not mean the firmware works.
   - 2: `check-source.py` found that upstream moved something. The table below says what each check protects
     and what to do. Fix the cause (usually the patch), do not reach for `FORCE=1` unless you have read the
     code and can say why the check is now wrong; then fix the check too.
   - 3: no patch applies. Redo the two changes by hand from [What the patch does](#what-the-patch-does), save
     `git -C work/edgetx-<tag> diff > firmware/x9dp-f4-<version>.patch`, run again. Keep the old patch files:
     they are the patches for the old versions.
   - 4: the compiler stopped; the end of `out/build-main.log` says where. An F4-only error in a file under
     `targets/taranis` usually means upstream changed code that only F2 X9D+ builds ever compiled.
   - 5: the image is not what the bootloader or the firmware expects. Do not flash it. Read the report in
     `out/check-image-*.txt`.
3. **If the target is gone** (check `target-x9dp-2014` fails because the X9D+ 2014 branch or the F2 code under
   it was deleted): stop and tell the owner. Carrying a deleted target forward is a different job and needs
   their decision.
4. **Read `tools/upstream-diff.sh work/edgetx-<tag>`** (add `--full` for the diff itself). The scripts check
   what was known to matter in 2.12.6; this step is for what nobody thought of. Report every change in
   `targets/taranis`, in `targets/common/arm/stm32` that is inside `#if defined(STM32F4)` or `STM32F2`, in the
   bootloader, and in `telemetry/crossfire*`, even if it looks harmless.
5. **Look for new CPU-dependent code**:
   `grep -rn "STM32F2\|STM32F4\|STM32F205\|STM32F407" radio/src --include='*.cpp' --include='*.h' --include='*.c' --include='CMakeLists.txt'`
   and compare with the list in the table above. A new `#if defined(STM32F2)` branch that the X9D+ used to
   take is now not taken, and the F4 branch was written with other radios in mind.
6. **Write down what you found** in the issue or to the owner: what the scripts reported, what you read, what
   you did not check. Flashing is the owner's decision.
7. **After the owner has run it on the radio**: copy the two `.bin` files and, if new, the patch into
   `firmware/`, regenerate `firmware/SHA256SUMS` (`cd firmware && shasum -a 256 *.bin *.patch > SHA256SUMS`),
   update the version numbers in `README.md`, add a row to the [build log](#build-log), clear the pre-release
   flag of the release if there is one.

What `tools/check-source.py` checks. FAIL stops `tools/build.sh`, WARN does not.

| Check              | Level | What it protects                                                                                                                                          |
| ------------------ | ----- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `target-x9dp-2014` | FAIL  | `PCB=X9D+` without `PCBREV` still exists with `FLAVOUR x9d+` and `CPU_TYPE_FULL STM32F205xE`: the place the patch edits                                   |
| `flavour-mapping`  | FAIL  | `FLAVOR=x9dp` still means `-DPCB=X9D+`                                                                                                                    |
| `build-script`     | FAIL  | `build-gh.sh` still takes `EXTRA_OPTIONS` and leaves `<flavour>-<sha>.bin` in the source root                                                             |
| `build-image`      | FAIL  | the build container can be read from upstream's workflow                                                                                                  |
| `hse-12mhz`        | FAIL  | the taranis family is built for a 12 MHz oscillator, which is what this board has                                                                         |
| `f4-pll`           | FAIL  | the F4 PLL constants give 168 MHz from 12 MHz                                                                                                             |
| `f4-bus-freq`      | FAIL  | 2.12: `CPU_FREQ` and the APB frequencies in `hal.h` match that clock. 3.0: `hw_defs/x9d+.json` has the stock F2 values the patch replaces, or the F4 ones |
| `hw-desc-hookup`   | FAIL  | 3.0 only: the description file is chosen by flavour and `hal_settings.h` is generated from it                                                             |
| `hw-desc-timers`   | FAIL  | 3.0 only: the template turns the `timers` section into `CPU_FREQ` and the other defines                                                                   |
| `cpu-f407xg`       | FAIL  | `STM32F407xG` still means F4, 1M flash, linker layout `stm32f40x`                                                                                         |
| `f4-common`        | FAIL  | Cortex-M4 flags and the F407 vector table                                                                                                                 |
| `linker-layout`    | FAIL  | CCM at `0x10000000`, bootloader `0x8000`                                                                                                                  |
| `board-layout`     | FAIL  | `FLASHSIZE`, `BOOTLOADER_SIZE`, `FIRMWARE_ADDRESS`                                                                                                        |
| `mcu-id-check`     | FAIL  | the firmware accepts device ID `0x413`                                                                                                                    |
| `fw-start-check`   | FAIL  | the bootloader accepts a firmware whose stack is in CCM; `check-image.py` applies the same rule                                                           |
| `bl-flash-check`   | WARN  | which file "Flash bootloader" accepts (documented under [Update order](#update-order-on-the-radio))                                                       |
| `bl-skip`          | WARN  | the bootloader never overwrites itself when it writes firmware                                                                                            |
| `bl-keys`          | WARN  | the key combination that enters the bootloader                                                                                                            |
| `lcd-prescaler`    | WARN  | the place the `-lcdslow` hunk edits                                                                                                                       |
| `crsf-baud-limit`  | WARN  | the CRSF baud table and its F4 limit; the owner's model uses 1.87M                                                                                        |
| `sample-mode`      | WARN  | "Sample Mode" still exists on the HARDWARE page (mentioned in the README)                                                                                 |

What `tools/check-image.py` checks: size; bootloader and firmware vector tables in the right address ranges;
the `BOOT` marker and the `x9d+-` flavour string in the first 1024 bytes; firmware stack in CCM (an F2 build
has it in SRAM and fails here); version strings; that the code loads the constant `0x413` and not `0x411` for
the MCU check (a byte-pattern heuristic: a WARN there means "look at the disassembly", not "broken"). The
official F2 file `x9dp-79f6964.bin` (2.11.9) fails three of these checks **[measured]**, which is the point.

Neither script can tell you that the display, the sticks or the module port work. Only the radio can.

## Breaking changes to look for

In release notes, in `tools/upstream-diff.sh`, and in your own reading. For each: what would go wrong on this
radio.

1. **The target is removed or renamed.** 2.11 was the last series with published F2 binaries; the X9D+ 2014
   target is still in the tree in 2.12.6 and in 3.0.0-rc1 **[source]**, kept alive by nobody in particular.
   When it goes, the pin definitions go with it.
2. **Build system.** New flavour names, a different output file, another container, a required new option, a
   new generator step. `tools/build.sh` depends on `FLAVOR`, `EXTRA_OPTIONS`, `GITHUB_REF` and the output
   name.
3. **Clock and bus frequencies.** Any change to `f4/system_clock.c`, `HSE_VALUE`, `CPU_FREQ`,
   `PERI1_FREQUENCY`, `PERI2_FREQUENCY`. Other F4 radios in the taranis family share these files, so a change
   made for them changes this build. Wrong values show up as a dead USB port, wrong baud rates, a fast or slow
   clock.
4. **Memory layout and bootloader.** `BOOTLOADER_SIZE`, the linker scripts, `isFirmwareStart()`,
   `isBootloaderStart()`, the bootloader's flashing code. A new layout means the bootloader on the radio and
   the firmware must be changed together, and the order matters (see below).
5. **F2-only or F4-only branches.** The X9D+ 2014 was an F2 radio for its whole life; code paths for "STM32F4
   in the taranis family" were written for X9D+ 2019, X7 ACCESS, X-Lite, RadioMaster and Jumper radios. A new
   `#if defined(STM32F4)` may assume hardware this board does not have (for example `board_set_bor_level()` is
   called only for RadioMaster in 2.12.6).
6. **Storage format.** Models and radio settings are YAML files on the SD card (`MODELS/`, `RADIO/`). A newer
   firmware converts them on the first start; going back to an older firmware with converted files is not
   something to count on **[docs]**. This is why the card is copied before every update.
7. **SD card pack.** Each release series has its own pack (`edgetx-sdcard` releases, variant `bw212x64` for
   this screen). Firmware 2.12.6 does not read `edgetx.sdcard.version` (no reference outside translation
   strings) **[source]**, so a mismatch gives no warning: you have to check it yourself.
8. **Lua.** Changes to the Lua API or to memory available to scripts. The script that matters here is the
   ExpressLRS one in `SCRIPTS/TOOLS`. On F4 the Lua heap is in CCM (64 KB, 41 KB used by the firmware itself
   in 2.12.6) **[source]**.
9. **CRSF and the external module port.** The baud-rate table (`115k, 400k, 921k, 1.87M, 3.75M, 5.25M` in
   2.12.6), its F4 limit, "Sample Mode", the soft-serial and USART drivers. The model stores the baud rate as
   an index, so a reordered table silently changes the rate.
10. **ADC, audio, USB.** Not verified on this radio even for 2.12.6 (see open items), so a change here cannot
    be compared with a known-good state yet.
11. **Options that are off in this build.** The stock X9D+ option set is kept; `PXX2`, `BLUETOOTH`, `AFHDS3`,
    `ENABLE_SERIAL_PASSTHROUGH`, `USB_SERIAL`/CLI, exFAT are off as upstream leaves them for this target. If a
    new version turns one on by default, note it; do not turn options on yourself (see decided items).

## Update order on the radio

Short version: copy the card, put the new file on the card, write the firmware from the bootloader, start the
radio, then (only if needed) the bootloader, the SD pack and the scripts, then test. The steps below say why
in that order and what is known about each.

How the two flashing paths work **[source]**:

- The `.bin` holds the bootloader in its first `0x8000` bytes and the firmware after it.
- **Bootloader, "Write Firmware"** (`radio/src/bootloader/bin_fw_files.cpp`): lists `.bin` files in
  `FIRMWARE/`, seeks past the first `0x8000` bytes of the file and writes the rest at `0x08008000`. It never
  rewrites itself. It accepts a file when `isFirmwareStart()` passes: stack pointer in CCM or SRAM, two
  vectors in flash.
- **Running firmware, "Flash bootloader"** (`radio/src/io/bootloader_flash.cpp`,
  `gui/common/stdlcd/radio_sdmanager.cpp`): in the SD card browser a long press on a `.bin` offers "Flash
  bootloader" when the first 1024 bytes of the file contain `x9d+-` and the `BOOT` marker. It writes the first
  `0x8000` bytes of that file to `0x08000000`.
- Consequences, derived from the two points above and the bytes of the official files, not tried:
  - The F4 bootloader on this radio would accept the **official F2 `x9dp` file** (its stack pointer is
    `0x20020000`, which passes the F4 test). The result is the "Wrong MCU" screen. It is recoverable: the
    bootloader is untouched, so write the right file again. Still, keep such files out of `FIRMWARE/`.
  - "Flash bootloader" would also accept an official F2 `x9dp` file (same flavour string). An F2 bootloader
    refuses F4 firmware (stack in CCM fails its test), so after that only SWD helps. Never use "Flash
    bootloader" on a file that did not pass `tools/check-image.py`.
  - A failed or interrupted "Write Firmware" leaves the bootloader intact: repeat it. A failed or interrupted
    "Flash bootloader" leaves no way in except SWD.

The steps:

0. **Before anything**: the new `.bin` passed `tools/check-image.py`, its checksum matches `SHA256SUMS`,
   battery charged, module antenna fitted if the module will be powered. Know where the previous `.bin` is.
1. **Copy the whole SD card to a computer.** Models and settings exist only there. Either take the card out,
   or start the radio in the bootloader and plug in USB: the card appears as a disk. On 2026-12-04 the
   bootloader enumerated as "FrSky Taranis Bootloader" (VID `0483`, PID `5720`, Full Speed, mass storage), one
   disk, the SD card (1 GB, FAT16); reading ran at 0.44 MB/s, writing at 0.12 MB/s, and a written 8 MB file
   read back with the right checksum **[report]**. A copy from before the 2.12 update is on the owner's
   computer.
2. **Put the new firmware on the card**: `FIRMWARE/x9dp-f405-<version>-<commit>.bin`, name unchanged. Keep the
   previous F405 file next to it for rollback. Old F205 files were moved to `FIRMWARE/OLD-F205` on 2026-12-04
   **[report]**; never pick anything from there.
3. **Write the firmware from the bootloader.** Enter the bootloader: power on with both horizontal trims held
   towards the centre (`BOOTLOADER_KEYS 0x42` **[source]**; the trim positions are from EdgeTX documentation
   **[docs]**; the bootloader of this build has been seen running on this radio, how it was entered was not
   recorded **[report]**). Choose "Write Firmware", pick the file, hold ENTER. **[not verified]** on this
   radio: the first and only flash so far was over SWD. Until the owner has done this once, have the ST-Link
   at hand.
4. **Start normally.** The first start of a new series converts models and settings **[docs]**. Note anything
   on the screen: warnings, missing models. 2.12.6 started on the card that came from 2.11 **[report]**.
5. **Bootloader** (optional). The bootloader does not have to match the firmware version; it has to be an F4
   build with the same layout. Update it when the release notes name a bootloader fix you need, and only with
   SWD recovery available, because this is the one step that can leave the radio without a way in. Radio menu
   (long press MENU), SD card page, `FIRMWARE/`, long press ENTER on the same `.bin` you just flashed, "Flash
   bootloader". **[not verified]** on this radio. If the layout changed (`BOOTLOADER_SIZE`, the linker script,
   or the start checks: `tools/check-source.py` fails on `linker-layout`, `board-layout` or `fw-start-check`),
   the old bootloader would put the new firmware at the old address or refuse it. Then skip step 3 and write
   the whole file over SWD, bootloader and firmware together (derived from the code, not tried).
6. **SD card pack.** From the `edgetx-sdcard` releases take the pack for the firmware's series, variant
   `bw212x64` (for 2.12.6: `sdcard-bw212x64-v2.12.3.zip`, the newest 2.12 pack on 2026-12-04, sha256
   `4242b74f99d950fe2a409e93b768e8aec2ad4d71803c59114fbcc83e183907cd`). Copy it over the card **without**
   `MODELS` and `RADIO` and without deleting anything:
   `rsync -rtv --exclude MODELS --exclude RADIO <pack>/ <card>/` (`-rt`, not `-a`: FAT has no permissions).
   Done this way on 2026-12-04: 17 new files, no file of the owner's replaced with different content, `MODELS`
   and `RADIO` identical to the copy afterwards **[report]**. The pack can go on the card in step 2 together
   with the firmware; it was done before the first normal start here.
7. **Scripts and sounds.** The pack does not contain the ExpressLRS Lua script or voice files. The ELRS script
   lives in `SCRIPTS/TOOLS` (`elrsV3.lua` for ELRS 3.x, `elrs.lua` for 4.0) and has to match the module's
   firmware, not EdgeTX **[docs]**; the one on the card kept working after the update to 2.12.6 **[report]**.
   Voice packs come from the `edgetx-sounds` releases; the card still has the sounds from 2.11, and whether
   2.12 wants newer ones is **[not verified]**.
8. **Test** (the owner, on the bench, no propellers): display; sticks and calibration; every switch including
   the two push buttons; audio; USB joystick and storage from the running firmware; clock; model list;
   internal XJT telemetry; external module: CRSF at the baud rate that worked before (1.87M), ELRS Lua counter
   with zero bad packets at the packet rate in use. Record what was tested and by whom in the
   [build log](#build-log). Garbage on the display: flash the `-lcdslow` file the same way.
9. **Rollback**: bootloader, "Write Firmware", the previous F405 file. If models do not load afterwards,
   restore `MODELS` and `RADIO` from the copy made in step 1.

macOS writes `._*` and `.fseventsd` files to the card when it mounts it; they were there before 2026 and the
radio works with them **[report]**. Eject the disk before unplugging.

**First flash and recovery, over SWD.** ST-Link on U7: pin 72 SWDIO, 76 SWCLK, 74 GND, 14 NRST
(`images/u7-swd-pinout.jpg`). Never connect the ST-Link's 3.3 V while the radio battery is in.

```bash
st-info --probe                                    # expect chipid 0x413, flash 1048576
st-flash read backup.bin 0x08000000 0x100000       # keep this file
st-flash --reset write x9dp-f405-<version>-<commit>.bin 0x08000000
```

The whole file at `0x08000000`: bootloader and firmware in one go. Done this way for 2.12.6 on 2026-12-04,
with readback verification **[report]**. Whether the SWD wires are still fitted in the assembled radio: ask
the owner.

## Automatic builds

`.github/workflows/watch-edgetx.yml` runs every day at 05:17 UTC on a GitHub-hosted runner:

1. It asks GitHub for the latest EdgeTX release and, because `WATCH_RELEASE_CANDIDATES` is `"true"`, for the
   newest `vX.Y.Z-rcN` tag if it is ahead of the latest release.
2. A tag is skipped when `firmware/` already holds a build of it, a release `edgetx-<tag>-f405` exists, or an
   issue labelled `edgetx-watch` is titled `EdgeTX <tag>: ...`. So each upstream tag is handled once.
3. For a new tag it runs `tools/build.sh <tag>` and then `tools/ci-publish.sh`:
   - build passed: a **pre-release** `edgetx-<tag>-f405` with both `.bin` files, the patch, `SHA256SUMS` and
     `build-info.txt`, plus an issue "EdgeTX <tag>: F405 build ready, not tested on the radio";
   - anything else: an issue that says which stage failed, with the check output and the end of the log. No
     files are published.
   - Either way the issue contains the output of `tools/check-source.py` and `tools/upstream-diff.sh`, and it
     is assigned to the repository owner. The assignment is the notification. On 2026-12-04 the first run put
     a notification with reason `assign` into the owner's GitHub inbox, and both the issue and the failed run
     arrived by e-mail **[measured]**; the mobile app depends on the owner's notification settings **[docs]**.
4. All files of the run, including logs and the `.elf`, are kept as a workflow artifact for 90 days.

Working with it:

- Build a tag by hand: `gh workflow run watch-edgetx.yml -f tag=v2.12.7`. Add `-f publish=false` for a dry run
  that only leaves the workflow artifact. A manual run ignores the "already seen" rule.
- After fixing a patch for a tag whose issue says "does not apply": commit the new patch, run the workflow by
  hand for that tag, close the old issue with a link to the new one.
- When the owner has tested a build on the radio: step 7 of [Porting](#porting-to-a-new-edgetx-tag).
- To stop release-candidate builds set `WATCH_RELEASE_CANDIDATES` to `"false"` in the workflow file.
- GitHub disables scheduled workflows in a repository with no activity for 60 days **[docs]**. The workflow
  re-enables itself through the API on every scheduled run, which is the usual way to keep the schedule alive;
  whether that is enough here is **[not verified]**. If no issue appears within a few days of an upstream
  release, look at the Actions tab.
- The workflow uses only the repository's own `GITHUB_TOKEN` (issues and releases of this repository). It has
  no other secrets. The EdgeTX build runs in upstream's container with only the EdgeTX source tree mounted.

An automated build is never a tested build. The issue stays open until someone has run the firmware on the
radio or decided to skip the version.

## Flashing rules

- Normal path: [Update order](#update-order-on-the-radio). It works only because the chip already holds an F4
  bootloader from our own build.
- Never flash an official `x9dp`, `x9dp2019` or any other target's file, and never use "Flash bootloader" with
  one.
- Never write option bytes, never enable read protection, never mass-erase without the owner's explicit
  go-ahead. Back up the current flash contents first (`0x08000000`, 1 MB) and keep the file.
- Flashing is the owner's decision each time. Prepare the files, show the checks, and wait.
- Do not write to the owner's SD card beyond what they asked for, and never without a copy of the card.

## Things already decided, do not reopen without a reason

- No separate "F405" CPU type: F405 and F407 share the device ID and differ only by Ethernet and DCMI.
- No lower clock, no `-O2`, no BOR option bytes, no extra protocols or options "because flash is free".
- ADC sample time and flash prefetch (ST errata ES0182 2.2.15) are changed only if the owner sees stick jitter
  that was not there before.
- External module over the AUX port is a port from the Horus family, not a flag.
- The MCU check is not patched out. The firmware is built for the chip that is fitted.

## Build log

Add a row for every version that was built, whether or not it was flashed.

| EdgeTX    | Commit    | Built      | Patch                     | Container                          | On the radio                                                                                                                                                         |
| --------- | --------- | ---------- | ------------------------- | ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 2.12.6    | `d218bfe` | 2026-12-04 | `x9dp-f4-2.12.6.patch`    | `ghcr.io/edgetx/edgetx-dev:2.12`   | Flashed over SWD 2026-12-04. Works: bootloader screen, bootloader USB storage, normal start, ELRS Lua, CRSF 1.87M F1000. Not tested: see open items. SD pack 2.12.3. |
| 3.0.0-rc1 | `d6bffc8` | 2026-12-04 | `x9dp-f4-3.0.0-rc1.patch` | `ghcr.io/edgetx/edgetx-dev:latest` | Never flashed. Built and passed the file checks only; release candidate.                                                                                             |

## EdgeTX 3.0

Ported to `v3.0.0-rc1` on 2026-12-04: it builds and passes the file checks. **Nothing of 3.0 has run on the
radio.** Upstream's own note for this release says F2 radios must not use it; this radio can only because of
the F405.

What changed for this build, compared with 2.12.6 **[measured]** unless tagged otherwise:

- The X9D+ 2014 target is still there (`FLAVOUR x9d+`, `CPU_TYPE_FULL STM32F205xE`, `PCBREV` now defaults to
  `2014`), and `FLAVOR=x9dp` still maps to `-DPCB=X9D+`.
- `targets/taranis/hal.h` lost about 2100 lines. Pins, timers and settings are generated at build time from
  `radio/src/boards/hw_defs/x9d+.json` by `radio/util/hw_defs/` into `hal_settings.h` and other files. That
  JSON holds the F2 bus frequencies, so the 2.12 patch alone would give an F4 running at 168 MHz with every
  timer and UART computed for 120 MHz. See [What the patch does](#what-the-patch-does) for the 3.0 patch.
- Checked on the build: the generated `hal_settings.h` has `CPU_FREQ 168000000`, `PERI1_FREQUENCY 42000000`,
  `PERI2_FREQUENCY 84000000`; compile flags are the same set as for 2.12.6 plus `-DX9DP_F4`; the image is
  516752 bytes, flash 504.63 KB of 1024, CCM 42.05 KB of 64, SRAM 19.64 KB of 112; the bootloader banner reads
  `EdgeTX Bootloader - v3.0.0-rc1`, the id string `edgetx-x9d+-3.0.0`.
- The files are in the pre-release
  [`edgetx-v3.0.0-rc1-f405`](https://github.com/petrochen/taranis-x9d-plus-f405/releases/tag/edgetx-v3.0.0-rc1-f405),
  built by the workflow on a GitHub runner. They differ from the local build only in the digits of the build
  time string (4 and 5 bytes), same container digest.
- Negative test: the same build with the JSON change left out stops at the `#error` in `hal.h`.
- `tools/build-gh.sh` writes its output to `OUTDIR`, which defaults to the directory it is started from, so
  the file still lands in the source root. The build tree moved to `build/ci-firmware/`.
- The build container is `ghcr.io/edgetx/edgetx-dev:latest`, a moving tag: a later rebuild may use a different
  compiler. `build-info.txt` records the image digest.
- CPU-dependent code: preprocessor conditions on `STM32F2`, `STM32F4`, `STM32F205`, `STM32F407` in `radio/src`
  outside `thirdparty` and other radios' targets, compared line by line with 2.12.6 (49 lines against 46).
  Gone: the bus frequency block in `hal.h`, now in the JSON. New: three in `stm32_spi_h5.cpp`, which is
  compiled for `CPU_TYPE STM32H5` only and is absent from this build's `compile_commands.json`; one each in
  `abnormal_reboot.cpp` and `flash_driver.cpp`, both inside `BOOTLOADER_DFU` code, an option only the Horus
  family defines. Nothing new distinguishes F2 from F4 in code this build compiles. The ADC sample time in the
  JSON is the same value as in 2.12.6 (`LL_ADC_SAMPLINGTIME_28CYCLES`).
- The USB strings are now generated from the JSON (`FrSky`, `Taranis`); whether the bootloader still
  enumerates as "FrSky Taranis Bootloader" is **[not verified]**.
- `tools/upstream-diff.sh` reports 135 changed files in the paths this build depends on, including the USB,
  serial and CRSF code. They were not read one by one.

For the owner, from the upstream release notes **[docs]**:

- 3.0 is mostly a colour-radio release. For a B&W radio: Min, Max and Subtrim of outputs can use a GVar or
  another source (long press ENTER), RSSI/RQly on the free 4th line of the telemetry screen, PAGE keys move
  the cursor when editing a name, a confirmation before deleting an input or mix line, optional key lock,
  automatic clock drift compensation, a fix for an X9D+ crash in Master/SBUS trainer mode.
- **Reversed inputs now reverse their trim too.** A trim set on older firmware for an input reversed by a
  negative weight or an inverted curve acts in the opposite direction after the update. Every model has to be
  checked on the bench.
- Trims no longer wake the backlight as a key press does.
- Going back from 3.0 to 2.12 without restoring the card copy is not advised.
- There is no SD card pack release for 3.0 yet, only the nightly `latest` pre-release of `edgetx-sdcard`.

Before 3.0 goes on the radio: finish the open items below on 2.12.6 first, so there is a known-good state to
compare with; wait for the 3.0.0 release and its SD card pack unless the owner wants to test a candidate.

## Open items (2026-12-04)

- Works on the assembled radio: bootloader screen at 21 MHz, USB storage and SD read/write from the
  bootloader, a normal start, the ELRS Lua script, CRSF at 1.87M with F1000 (ELRS Lua 0/1001) **[report]**.
- Not tested: "Write Firmware" from the bootloader, "Flash bootloader", ADC (sample time drops from 1.87 µs to
  1.33 µs at the same register value), audio, USB from the running firmware, clock and backup RAM, internal
  XJT telemetry, CRSF at 400k and 921k, which Sample Mode the 1.87M result was taken with.
- U7 pin 99 to ground not rung out (ST errata ES0182 2.2.8).
- Whether the SWD wires stayed in the radio is not recorded.
