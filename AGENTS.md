# Notes for an agent maintaining the firmware of this radio

You are asked to move this radio to a newer EdgeTX version, or to rebuild the current one. Read this file
first. The owner wants facts: say what you measured, what you read in the source, and what you did not check.

## The hardware you are building for

- FrSky Taranis X9D Plus, pre-2019, board `X9D_MAIN PLUS REV0.3`. EdgeTX target: `x9d+` (`FLAVOR=x9dp`,
  `PCB=X9D+`, the 2014 branch, **not** `x9dp2019`, which has a different pinout).
- MCU: **STM32F405VGT6** instead of the stock STM32F205. Device ID `0x413` (`DBGMCU_IDCODE = 0x10076413`), 1
  MB flash, 12 MHz external oscillator.
- No official EdgeTX binary fits this radio. The official `x9dp` build is for F2 and stops at "Wrong MCU";
  2.11 was the last series that shipped it at all.
- Hardware changes that touch firmware behaviour:
  - S.Port receive path: Q9 and R82 replaced by an SN74LVC1G14, R80 = 100 kΩ. Intended to allow CRSF above
    400k on the external module. As-built photos are in the README, section 3. Bench-tested 2026-12-04: CRSF
    at 1.87M, F1000, no bad packets in the ELRS Lua counter. If telemetry or CRSF fails, this is the first
    suspect, and it is a hardware problem, not a build problem.
  - Two toggle switches replaced by momentary push buttons. This is a radio setting (Hardware menu), not a
    build option. Which positions: not documented, ask the owner.
- Not changed: module-bay power switch, audio amplifier, AUX port.

## What the patch does

`firmware/x9dp-f4-2.12.6.patch` touches two files:

1. `radio/src/targets/taranis/CMakeLists.txt`, in the `PCB STREQUAL X9D+` branch for the 2014 revision: option
   `X9DP_F4` sets `CPU_TYPE_FULL` to `STM32F407xG` instead of `STM32F205xE`; option `X9DP_F4_LCD_SLOW` adds a
   define.
2. `radio/src/targets/taranis/hal.h`: with `X9DP_F4_LCD_SLOW`, `LCD_SPI_PRESCALER` is `SPI_CR1_BR_0` (10.5
   MHz) instead of `0` (21 MHz on F4).

In 2.12 everything else is derived from `CPU_TYPE_FULL`: core flags, clock setup (`f4/system_clock.c`), linker
script, device ID check, `RTC_BACKUP_RAM`. That is why the patch is small. Do not assume it stays that way:
check it for every new version (below).

## Updating to a new EdgeTX tag

1. Clone the tag with submodules:

   ```bash
   git clone --depth 1 --branch vX.Y.Z --recurse-submodules --shallow-submodules https://github.com/EdgeTX/edgetx.git
   ```

2. Check that the target still exists before anything else:
   `grep -n 'X9D+' radio/src/targets/taranis/CMakeLists.txt` and look for the 2014 branch with
   `CPU_TYPE_FULL STM32F205xE`. If the X9D+ 2014 branch or the F2 code it depends on has been removed, stop
   and report to the owner. Carrying a deleted target forward is a different job and needs their decision.
3. `git apply --check ../firmware/x9dp-f4-<old>.patch`. If it does not apply, do not force it. Re-make the two
   changes by hand from the description above and save a new patch named for the new version.
4. Re-read what `CPU_TYPE_FULL STM32F407xG` now implies. Compare against the list in the README section
   "Firmware": clock (168 MHz from `HSE_VALUE=12000000`), linker script (1 MB flash, CCM), device ID check
   (`0x413`), any new F2-only or F4-only `#if` in `targets/taranis`. Report every difference you find, even if
   it looks harmless.
5. Build with the image the official CI uses for that version. Read the tag from
   `.github/workflows/build_fw.yml` (for 2.12 it is `ghcr.io/edgetx/edgetx-dev:2.12`):

   ```bash
   docker run --rm --platform linux/amd64 -v "$PWD":/src -w /src \
     -e FLAVOR=x9dp -e EXTRA_OPTIONS="-DX9DP_F4=ON" -e GITHUB_REF=refs/tags/vX.Y.Z \
     ghcr.io/edgetx/edgetx-dev:<tag> ./tools/build-gh.sh
   ```

   Build the fallback too, with `-DX9DP_F4=ON -DX9DP_F4_LCD_SLOW=ON`, unless the owner has confirmed the
   display works at the fast setting.

6. Check the binary before it goes anywhere near the radio. For 2.12.6 these held:
   - offset 0: initial stack pointer `0x10010000` (end of CCM), and the string `EdgeTX Bootloader - vX.Y.Z`;
   - offset `0x8000`: second vector table and the version string `edgetx-x9d+-X.Y.Z`;
   - the code compares the device ID with `0x413` and not with `0x411`;
   - compile flags in `compile_commands.json`: `-mcpu=cortex-m4 -mfpu=fpv4-sp-d16 -mfloat-abi=hard`,
     `-DSTM32F407xx -DSTM32F407xG -DHSE_VALUE=12000000`;
   - size well under 1 MB (2.12.6: 516160 bytes).

   If any of these differ, find out why before going on.

7. Name the files `x9dp-f405-X.Y.Z-<commit>.bin` and `...-lcdslow.bin`, put them and the new patch in
   `firmware/`, regenerate `SHA256SUMS` (`shasum -a 256 *.bin *.patch > SHA256SUMS`), and update the version
   numbers and the build command in `README.md`.
8. Take the SD card pack that matches the release series (EdgeTX `edgetx-sdcard` releases, variant
   `bw212x64`). The owner must copy it to the card; models and settings on the card belong to them, do not
   overwrite `MODELS` or `RADIO`.

## Flashing rules

- Normal path: copy the `.bin` to `FIRMWARE/` on the SD card, start the radio with both horizontal trims held
  inwards, and flash from the bootloader menu. This works only because the chip already holds an F4 bootloader
  from our own build. As of 2026-12-04 this path has **not** been tested on this radio; until the owner
  confirms it, treat SWD as the only proven way.
- Recovery and first flash: ST-Link over SWD (pins 72 SWDIO, 76 SWCLK, 74 GND, 14 NRST of U7; see
  `images/u7-swd-pinout.jpg`), whole file at `0x08000000`, then verify by readback. Never connect 3.3 V from
  the ST-Link while the radio battery is in.
- Never flash an official `x9dp`, `x9dp2019` or any other target's file.
- Never write option bytes, never enable read protection, never mass-erase without the owner's explicit
  go-ahead. Back up the current flash contents first (`0x08000000`, 1 MB) and keep the file.
- Flashing is the owner's decision each time. Prepare the files, show the checks, and wait.

## After an update, ask the owner to check

Display, sticks and calibration, all switches including the two push buttons, audio, USB joystick and storage,
SD card, internal XJT telemetry, external module (CRSF baud rate that worked before). Record what was actually
tested and by whom. If the display shows garbage, flash the `lcdslow` file.

## Things already decided, do not reopen without a reason

- No separate "F405" CPU type: F405 and F407 share the device ID and differ only by Ethernet and DCMI.
- No lower clock, no `-O2`, no BOR option bytes, no extra protocols "because flash is free".
- ADC sample time and flash prefetch (ST errata ES0182 2.2.15) are changed only if the owner sees stick jitter
  that was not there before.
- External module over the AUX port is a port from the Horus family, not a flag.

## Open items (2026-12-04)

- On the assembled radio these work: bootloader screen at 21 MHz, USB storage and SD read/write from the
  bootloader, a normal start, the ELRS Lua script. Not tested: ADC, audio, the bootloader update from SD.
- U7 pin 99 to ground not rung out.
- SN74LVC1G14 with R80 = 100 kΩ works at 1.87M (F1000, ELRS Lua 0/1001). Other baud rates, the Sample Mode
  used and internal XJT telemetry are not recorded.
