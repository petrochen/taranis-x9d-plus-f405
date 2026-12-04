# FrSky Taranis X9D+ (pre-2019): STM32F405 swap and current EdgeTX

Notes, pictures and a firmware patch for an old Taranis X9D Plus (board `X9D_MAIN PLUS REV0.3`). The stock
STM32F205 is replaced by an STM32F405VGT6 so the radio can run EdgeTX 2.12 and later, and the S.Port receive
path is rebuilt for CRSF above 400k.

For whoever maintains the firmware, human or agent: [AGENTS.md](AGENTS.md) has the build, the checks for a new
EdgeTX version, the update order on the radio and the automatic builds.

**Status, 2026-12-04.** The radio is reassembled and starts EdgeTX 2.12.6. The S.Port mod works on the bench:
CRSF at 1.87M with an ELRS module at F1000, no bad packets. Everything still marked "bench" below is not
tested yet. Statements are tagged: **measured** (seen on this board), **source** (someone else's result,
linked), **not verified**.

[![Main board](images/board-main.jpg)](images/board-main-full.jpg)

Main board with the F405 fitted, before the S.Port mod. Stitched from 55 microscope frames; click for the
full-resolution picture (9931 × 3762). The colour patches on the white connectors are a stitching artefact
(the frames differ in colour balance), not marks on the board.

## Why

EdgeTX 2.11 is the last release series for radios on STM32F2, and the pre-2019 X9D+ is one of them. The target
itself is still in the 2.12 source tree; only the CPU type keeps it out of the releases. F205 and F405 are
pin-compatible in LQFP100, so swapping the chip and changing one CMake variable gives a supported F4 radio
with twice the flash (1 MB) and an FPU.

## What was done

| #   | Mod                                             | State                     | Evidence                                                                                                             |
| --- | ----------------------------------------------- | ------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| 1   | U7: STM32F205 → STM32F405VGT6                   | done                      | measured: `DBGMCU_IDCODE = 0x10076413`, core at 168.0 MHz from the 12 MHz oscillator (cycle counter)                 |
| 2   | EdgeTX 2.12.6 built for F4, flashed over SWD    | done, bench pending       | measured: image verified by readback, scheduler runs; the assembled radio starts 2.12.6 and runs the ELRS Lua script |
| 3   | S.Port receive: Q9 + R82 → SN74LVC1G14          | done, works at 1.87M      | measured: ELRS Lua counter 0/1001 at 1.87M, F1000; idea from ELRS issue #2108 (LVC1G04 there); photos in section 3   |
| 4   | Two momentary push-button switches, switch caps | done                      | owner's report; positions not documented yet                                                                         |
| 5   | Permanent SWD pigtail into the battery bay      | planned                   | recovery path if a flash goes wrong                                                                                  |
| 6   | 32 mm 8 Ω speaker                               | optional, only if it fits | source: Oscar Liang, IntoFPV: a moderate improvement                                                                 |

Considered and dropped:

- **Replacing the module-bay power switch (Q2) with AO3401A.** Q2 is marked "A1T"; "A1" plus a lot code is the
  AO3401 marking in the AOS datasheet, so it is most likely the same part already (exact code not verified). A
  1 W ELRS module draws 0.44 A at 7.4 V (source: Oscar Liang), about 25 mV across such a switch. No report of
  this switch limiting a 1 W module was found.
- **PAM8302A class-D amplifier.** The board already has an amplifier (U4, marked "711", presumably TPA711).
  Audio comes from the DAC on PA4 with an I2C volume control; a 24 dB amplifier after another amplifier only
  adds clipping.
- **A direct wire from the MCU to the bay.** The EdgeTX F4 USART driver has no half-duplex without a buffer
  and no inversion, and the line is shared with the internal XJT.

## 1. MCU swap

- Part: STM32F405VGT6, LQFP100. Pin 1 is at the top right when the board is oriented as in the photo (the chip
  text is upside down).
- The board has a 12 MHz oscillator (U9, "SJK 12.000"), which matches `HSE_VALUE` of the Taranis targets.
- Before powering: check pin 74 to ground, pin 75 to 3.3 V, pin 73 to its VCAP capacitor. Pin 99 is VSS on
  F405 from die revision Z on (ST errata ES0182, 2.2.8); ringing it to ground on this board is still open.

![SWD points on U7](images/u7-swd-pinout.jpg)

## 2. Firmware

Stock EdgeTX 2.11.9 for X9D+ does start on the F405 but stops at "Wrong MCU": `checkValidMCU()` expects device
ID `0x411` (F2), the F405 reports `0x413`. Instead of patching that check, the firmware is built for F4.

The patch ([firmware/x9dp-f4-2.12.6.patch](firmware/x9dp-f4-2.12.6.patch), 2 files, 14 lines) adds two CMake
options to the X9D+ 2014 branch of `radio/src/targets/taranis/CMakeLists.txt`:

- `X9DP_F4`: sets `CPU_TYPE_FULL` to `STM32F407xG`. Everything else follows from that variable: Cortex-M4 with
  FPU, 168 MHz from 12 MHz HSE, 1 MB flash, 64 KB CCM, device ID check `0x413`. There is no "405" variant in
  EdgeTX; F405 and F407 differ only by Ethernet and DCMI, which EdgeTX does not use.
- `X9DP_F4_LCD_SLOW`: LCD SPI at 10.5 MHz instead of 21 MHz (stock F2: 15 MHz). A fallback in case the display
  shows garbage. Not needed on this radio: the bootloader screen is clean at 21 MHz (owner's observation).

EdgeTX 3.0 moved the pins and bus frequencies of a radio into a generated hardware description, so 3.0 needs
its own patch ([firmware/x9dp-f4-3.0.0-rc1.patch](firmware/x9dp-f4-3.0.0-rc1.patch), 3 files): the same two
options, the F4 bus frequencies in `radio/src/boards/hw_defs/x9d+.json`, and a compile-time check that they
match the 168 MHz clock. A 3.0.0-rc1 build exists and passes the file checks; it has not run on the radio.

Build (same container and build script as the official CI; needs git, python3 and Docker):

```bash
tools/build.sh v2.12.6
```

The script clones the tag, checks that the source still has everything this build relies on
([tools/check-source.py](tools/check-source.py)), applies the patch, builds both variants and checks the
resulting images ([tools/check-image.py](tools/check-image.py)). The commands behind it, the meaning of every
check, what to look at in a new EdgeTX version and the order of an update on the radio (firmware, bootloader,
SD card, scripts) are in [AGENTS.md](AGENTS.md).

A [scheduled workflow](.github/workflows/watch-edgetx.yml) looks for new EdgeTX releases once a day, runs the
same script and opens an issue with the result; a build that passes its checks is attached to a pre-release.
Such a build has not been on the radio: only the files in [firmware/](firmware/) have.

Prebuilt files are in [firmware/](firmware/), checksums in `SHA256SUMS`. Each `.bin` contains the bootloader
and is written whole. Rebuilding the same tag gives the same file except for the build time string (6 bytes).

Flashing:

- **First time: ST-Link only**, the whole file at `0x08000000`. The 2.11 bootloader built for F2 will most
  likely refuse an F4 image (stack pointer in CCM, `0x1001xxxx`); read in the 2.12.6 source, not tried.
- After that the chip holds an F4 bootloader and updates go from the SD card as usual, **but only with builds
  made with `X9DP_F4`**. An official `x9dp` or `x9dp2019` file must not be flashed: the first is for F2, the
  second has a different pinout.
- The target name is unchanged (`x9d+`), so the regular SD card pack and Companion profile for X9D+ apply.

Measured over SWD on the bare board: `RCC_PLLCFGR = 0x2740540C`, `RCC_CFGR = 0x940A`, `FLASH_ACR = 0x705`, FPU
enabled, `VTOR = 0x08008000`, no faults.

On the assembled radio, 2026-12-04:

- The F4 bootloader starts from the battery and its screen is clean at 21 MHz (owner's observation).
- Measured on a Mac: the radio enumerates as "FrSky Taranis Bootloader", USB Full Speed, and the SD card
  mounts. Reading the card ran at 0.44 MB/s, writing an 8 MB file at 0.12 MB/s, and the checksum matched after
  a remount. There is no figure from the old F205 to compare with.
- The SD card pack was updated to 2.12.3 this way.
- 2.12.6 starts normally: the model setup screen and the ELRS Lua script run (owner's observation).

Not verified: ADC (sample time drops from 1.87 µs to 1.33 µs), audio, USB in normal mode, internal XJT, the
bootloader's SD update, `RTC_BACKUP_RAM`.

## 3. S.Port receive path

On this board CRSF for an external module runs half-duplex over the S.Port pin (JR bay pin 5) on USART2. The
transmit side is fast logic (U5 inverter, U6 buffer). The receive side is a single NPN transistor (Q9) with a
pull-up (R82), and that limits the baud rate: 400k with R82 = 1 kΩ and OneBit sampling, nothing above (source:
ELRS issue #2108, EdgeTX PR #59).

| Stock                                       | Modified                                     |
| ------------------------------------------- | -------------------------------------------- |
| ![Stock circuit](images/sport-rx-stock.png) | ![Modified circuit](images/sport-rx-mod.png) |

The mod replaces Q9 and R82 with a single-gate inverter on the Q9 footprint. The source used SN74LVC1G04 or
SN74LV1T04 and reported 1.87M and F1000. Here an SN74LVC1G14 (Schmitt trigger) was at hand; its positive
threshold can be up to about 2 V at 3.3 V, and the stock R79/R80 divider (10 kΩ / 10 kΩ, measured) would leave
only 1.65 V at the input. So R80 goes to 100 kΩ. That was a calculation; the bench result below confirms it on
this board.

![Solder points](images/q9-solder-points.jpg)

![Schematic on the SOT-23-5 outline](images/q9-mod-schematic.png)

Steps:

1. Remove Q9 ("J6") and R82. Keep both for a rollback.
2. Place the SN74LVC1G14 shifted one lead pitch towards pad B, as in the photo in issue #2108: pin 2 on pad B,
   pin 3 bridged with solder to pad A, pin 4 on pad C, pin 1 left floating, pin 5 bent up.
3. Wire pin 5 to 3.3 V: the far pad of R82 (D), or the VCC pin of U5 or U6 (E).
4. 100 nF between pin 5 and ground, close to the package.
5. R80: 10 kΩ → 100 kΩ. Leave R79, U5, U6, R2, R81 alone.

Whether you need this at all: per the ELRS source, 400k is enough for packet rates up to 500 Hz. A faster link
only matters for 1000 Hz and for Lua script speed.

Rollback: Q9 and R82 back, R80 back to 10 kΩ.

### As built on this board (2026-12-04)

| Q9, R82 and R80 removed                                                    | SN74LVC1G14 ("C14R") in place                                                 |
| -------------------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| [![Empty pads](images/q9-1-pads.jpg)](images/q9-1-pads-full.jpg)           | [![Inverter placed](images/q9-2-inverter.jpg)](images/q9-2-inverter-full.jpg) |
| **Finished**                                                               | **Coated**                                                                    |
| [![Finished mod](images/q9-3-as-built.jpg)](images/q9-3-as-built-full.jpg) | [![Coated](images/q9-4-coated.jpg)](images/q9-4-coated-full.jpg)              |

Each picture links to the untouched 1920 × 1080 microscope frame.

Where the board differs from the steps above, as seen on the photos (the 3.3 V source is confirmed by the
owner):

- The 3.3 V pad of R82 came off during rework. Pin 5 is fed by a thin wire from the via that used to feed that
  pad.
- The capacitor sits between pin 5 and an enamelled wire that runs to pad A (ground). Its value is 100 nF by
  the plan; the part carries no marking.
- R80 is a larger "104" (100 kΩ) resistor soldered at an angle between pad A (ground) and pin 2 on pad B, not
  on its own pads. Electrically it is the same place.
- The last photo shows the area under a protective coating.

The photos show where the parts are, not that every joint is right: pin 3 on pad A is hidden under the end of
the resistor and no continuity check after the rework is recorded. The evidence that it works is the bench
result.

Bench result, 2026-12-04 (owner's readings): ELRS 2.4 GHz module in the bay, baud rate 1.87M in the model
setup, packet rate F1000. EdgeTX shows Status 1000 Hz, and the ELRS Lua script loads and shows 0/1001
(bad/good packets per second), so both directions work at 1.87M. Not recorded: the Sample Mode setting (Normal
or OneBit), 400k and 921k, internal XJT telemetry, a flight.

## Still to do on the bench

- Sticks and switches, audio, USB in normal mode, clock.
- Bootloader: update from SD with our own file.
- Internal XJT telemetry (proves the S.Port line survived the mod).
- ELRS module: 400k and 921k, and which Sample Mode the 1.87M result was taken with.
- Photos of the SWD pigtail and the new buttons.

[![Back board](images/board-back.jpg)](images/board-back-full.jpg)

Back board, JR bay side: 14 frames, only part of the board is covered. Click for full resolution (4389 ×
3671).

## Sources

- [ExpressLRS issue #2108](https://github.com/ExpressLRS/ExpressLRS/issues/2108): Q9/R82 replaced by an
  inverter, hand-drawn schematic and board photo.
- [EdgeTX discussion #2362](https://github.com/EdgeTX/edgetx/discussions/2362): X9D+ with an STM32F407.
- [EdgeTX PR #59](https://github.com/EdgeTX/edgetx/pull/59) and
  [ExpressLRS X9D troubleshooting](https://www.expresslrs.org/hardware/x9d-troubleshooting/): R82 and OneBit.
- [Oscar Liang, RadioMaster Ranger Micro](https://oscarliang.com/radiomaster-ranger-micro-nano-expresslrs-module):
  module current.
- [Oscar Liang, Taranis external module bay fix](https://oscarliang.com/taranis-external-module-died-fixed/):
  bay power circuit.
- ST DS8626 (STM32F405/407 datasheet), ST ES0182 (errata), TI SN74LVC1G14 datasheet, AOS AO3401 datasheet.
- EdgeTX v2.12.6 source: `radio/src/targets/taranis/hal.h`, `CMakeLists.txt`.

## License and warranty

The firmware patch and the binaries are derived from EdgeTX and are under GPL-2.0, like EdgeTX
([firmware/LICENSE](firmware/LICENSE)). Use everything here at your own risk: this is one person's board, and
several steps are not verified yet.
