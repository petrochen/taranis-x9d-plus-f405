#!/usr/bin/env python3
"""Check an EdgeTX source tree for everything the X9D+ 2014 / STM32F405 build relies on.

Usage: tools/check-source.py <edgetx source dir> [--json]

Run it on a fresh checkout of the tag you want to build, before applying the patch (it also passes on a
patched tree). Every check states what was true in v2.12.6, the last tag ported by hand. A FAIL means the
upstream code moved and the patch or the assumptions behind it must be reviewed by reading the named file:
see "Porting to a new EdgeTX tag" in AGENTS.md. Exit code 0: no FAIL. Exit code 2: at least one FAIL.
Only the Python standard library is used.
"""
import json
import pathlib
import re
import sys

args = [a for a in sys.argv[1:] if not a.startswith("--")]
if len(args) != 1:
    sys.exit(__doc__)
SRC = pathlib.Path(args[0])
AS_JSON = "--json" in sys.argv
results = []


def read(rel):
    p = SRC / rel
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None


def check(cid, level, rel, pattern, what, if_not):
    """level: FAIL (stops the build) or WARN (build goes on, an agent must look)."""
    text = read(rel)
    if text is None:
        ok, found = False, "file is missing"
    else:
        m = re.search(pattern, text, re.S | re.M)
        ok, found = bool(m), ("line %d" % (text.count("\n", 0, m.start()) + 1) if m else "pattern not found")
    results.append({"id": cid, "ok": ok, "level": "PASS" if ok else level, "file": rel, "found": found,
                    "what": what, "if_not": if_not})
    return ok


T = "radio/src/targets/taranis/"

# --- the target itself -------------------------------------------------------------------------------------
check("target-x9dp-2014", "FAIL", T + "CMakeLists.txt",
      # stock: FLAVOUR x9d+ followed by the F205 CPU type; patched (either patch): our comment and option follow
      r"elseif\(PCB STREQUAL X9D\+\).*?else\(\)\s+set\(DEFAULT_INTERNAL_MODULE XJT_PXX1[^\n]*\)\s+"
      r"set\(FLAVOUR x9d\+\)\s+(?:set\(CPU_TYPE_FULL STM32F205xE\)|#[^\n]*STM32F205 replaced by STM32F405VG"
      r"[^\n]*\n(?:\s*#[^\n]*\n)*\s*option\(X9DP_F4 )",
      "PCB=X9D+ without PCBREV is still a target: FLAVOUR x9d+, CPU_TYPE_FULL STM32F205xE",
      "Upstream changed or removed the 2014 X9D+ branch (EdgeTX stopped publishing F2 builds after 2.11). "
      "The patch context is gone. If the branch was only edited, redo the patch. If the target was removed, "
      "its CMake branch and the PCBX9DP pin block in hal.h have to be carried over from the last tag that had them.")
check("flavour-mapping", "FAIL", "tools/build-common.sh",
      r"x9dp\)\s+BUILD_OPTIONS\+=\"-DPCB=X9D\+\"",
      "tools/build-common.sh maps FLAVOR=x9dp to -DPCB=X9D+",
      "The build script no longer knows the flavour. Call cmake directly with -DPCB=X9D+ -DX9DP_F4=ON, "
      "or add the mapping back in the patch.")
check("build-script", "FAIL", "tools/build-gh.sh",
      r"EXTRA_OPTIONS.*GIT_SHA_SHORT.*firmware\.bin \"(?:\.\.|\$\{OUTDIR\})/\$\{fw_name\}\.bin\"",
      "tools/build-gh.sh takes EXTRA_OPTIONS and leaves <flavour>-<sha>.bin in the source root "
      "(2.12: '../', 3.0: OUTDIR, which defaults to the directory the script is started from)",
      "tools/build.sh in this repository depends on that file name and on EXTRA_OPTIONS: adapt it.")
check("build-image", "FAIL", ".github/workflows/build_fw.yml",
      r"ghcr\.io/edgetx/edgetx-dev:[\w.\-]+",
      "upstream CI names its build container (ghcr.io/edgetx/edgetx-dev:<tag>), tools/build.sh reads it from here",
      "Find the container upstream builds firmware in and pass it to tools/build.sh as IMAGE=...")

# --- clock: the board has a 12 MHz oscillator ---------------------------------------------------------------
check("hse-12mhz", "FAIL", T + "CMakeLists.txt", r"^set\(HSE_VALUE 12000000\)",
      "the taranis family is built with HSE_VALUE 12000000",
      "The oscillator on this board is 12 MHz (marking SJK 12.000). If the family default changed, "
      "set HSE_VALUE 12000000 inside the X9DP_F4 branch of the patch.")
check("f4-pll", "FAIL", "radio/src/targets/common/arm/stm32/f4/system_clock.c",
      r"#define PLL_M LL_RCC_PLLM_DIV_12\s+#define PLL_N 336\b.*?LL_FLASH_SetLatency\(LL_FLASH_LATENCY_5\)",
      "F4 clock setup: PLL_M 12, PLL_N 336 (12 MHz / 12 * 336 / 2 = 168 MHz), flash latency 5",
      "The F4 PLL setup changed. Work out SYSCLK for a 12 MHz HSE by hand; it must be 168 MHz with 48 MHz for "
      "USB, and it must still match CPU_FREQ/PERI*_FREQUENCY in targets/taranis/hal.h.")
HW_JSON = "radio/src/boards/hw_defs/x9d+.json"
if read(HW_JSON) is None:
    # EdgeTX 2.12: fixed block at the top of hal.h
    check("f4-bus-freq", "FAIL", T + "hal.h",
          r"#elif defined\(STM32F4\)\s+#define CPU_FREQ\s+168000000\s+#define PERI1_FREQUENCY\s+42000000\s+"
          r"#define PERI2_FREQUENCY\s+84000000",
          "hal.h: on F4 CPU_FREQ 168 MHz, APB1 42 MHz, APB2 84 MHz (every baud rate and timer is derived from these)",
          "Bus frequencies for F4 changed in hal.h: check them against system_clock.c before building.")
else:
    # EdgeTX 3.0: hal_settings.h is generated from the flavour's JSON; the patch rewrites five values there
    F2 = {"cpu": "STM32F205xE", "cpu_type": "STM32F2", "cpu_freq": 120000000, "peri1_frequency": 30000000,
          "peri2_frequency": 60000000}
    F4 = {"cpu": "STM32F407xG", "cpu_type": "STM32F4", "cpu_freq": 168000000, "peri1_frequency": 42000000,
          "peri2_frequency": 84000000}
    try:
        d = json.loads(read(HW_JSON))
        got = {k: d["hardware"].get(k) for k in ("cpu", "cpu_type")}
        got.update({k: d["timers"].get(k) for k in ("cpu_freq", "peri1_frequency", "peri2_frequency")})
        mult = (d["timers"].get("timer_mult_apb1"), d["timers"].get("timer_mult_apb2"))
        ok = got in (F2, F4) and mult == (2, 2)
        found = "%s, timer multipliers %s" % (got, mult)
    except (ValueError, KeyError, AttributeError) as e:
        ok, found = False, "cannot read: %r" % e
    results.append({
        "id": "f4-bus-freq", "ok": ok, "level": "PASS" if ok else "FAIL", "file": HW_JSON, "found": found,
        "what": "hw_defs/x9d+.json: CPU and bus frequencies are the stock F2 values (120/30/60 MHz, the patch "
                "turns them into 168/42/84) or already the F4 ones; timer multipliers 2 and 2",
        "if_not": "The hardware description changed. hal_settings.h (CPU_FREQ, PERI1_FREQUENCY, PERI2_FREQUENCY) "
                  "is generated from it, so an F4 build with stale values runs every timer and UART at the wrong "
                  "rate. Work out the values for 168 MHz and redo the JSON hunk of the patch."})
    check("hw-desc-hookup", "FAIL", "radio/src/CMakeLists.txt",
          r"set\(HW_DESC_JSON \$\{FLAVOUR\}\.json\).*?AddHWGenTarget\(\$\{HW_DESC_JSON\} hal_settings hal_settings\.h\)",
          "the description is picked by flavour (x9d+.json) and hal_settings.h is generated from it",
          "The way the hardware description is chosen changed: find which file the x9d+ flavour is built from.")
    check("hw-desc-timers", "FAIL", "radio/util/hw_defs/hal_settings.jinja",
          r"\{% for name, val in timers %\}.*?#define \{\{ name \| upper \}\} \{\{ val \}\}",
          "hal_settings.jinja turns every 'timers' field into a #define (cpu_freq becomes CPU_FREQ)",
          "The template changed: check that CPU_FREQ and PERI*_FREQUENCY still come from the 'timers' section.")

# --- CPU type mapping the patch selects ---------------------------------------------------------------------
check("cpu-f407xg", "FAIL", T + "CMakeLists.txt",
      r"CPU_TYPE_FULL STREQUAL STM32F407xG\)\)\s+set\(CPU_TYPE STM32F4\)\s+add_definitions\(-DSTM32F40_41xxx "
      r"-DSTM32F407xx\)\s+set\(TARGET_LINKER_DIR stm32f40x\)\s+if \(CPU_TYPE_FULL STREQUAL STM32F407xG\)\s+"
      r"set\(TARGET_FLASH_SIZE 1M\)\s+add_definitions\(-DSTM32F407xG\)",
      "CPU_TYPE_FULL STM32F407xG gives CPU_TYPE STM32F4, -DSTM32F407xx -DSTM32F407xG, linker dir stm32f40x, 1M flash",
      "The patch sets CPU_TYPE_FULL STM32F407xG for the F405 (same die, IDCODE 0x413). If that value is gone or "
      "means something else, pick the CPU type that yields STM32F4 + 1M flash + the stm32f40x linker layout.")
check("f4-common", "FAIL", "radio/src/targets/common/arm/stm32/f4/CMakeLists.txt",
      r"cortex-m4.*?vectors_stm32f407xx\.c|vectors_stm32f407xx\.c.*?cortex-m4",
      "F4 common build: cortex-m4, vector table vectors_stm32f407xx.c",
      "The F4 common CMake file changed: check MCU flags (cortex-m4, hard float fpv4-sp-d16) and the vector table.")
check("linker-layout", "FAIL", "radio/src/boards/generic_stm32/linker/stm32f40x/layout.ld",
      r"0x10000000.*?BOOTLOADER_SIZE\s*=\s*0x8000|BOOTLOADER_SIZE\s*=\s*0x8000.*?0x10000000",
      "linker layout stm32f40x: CCM RAM at 0x10000000, bootloader 0x8000",
      "Memory layout changed. A different bootloader size means the bootloader on the radio and the firmware "
      "must be updated together (see 'Update order' in AGENTS.md); tools/check-image.py has to be adjusted too.")
check("board-layout", "FAIL", T + "board.h",
      r"defined\(STM32F407xG\)\s+#define FLASHSIZE\s+0x100000.*?#define BOOTLOADER_SIZE\s+0x8000\s+"
      r"#define FIRMWARE_ADDRESS\s+0x08000000",
      "board.h: FLASHSIZE 1M for STM32F407xG, BOOTLOADER_SIZE 0x8000, FIRMWARE_ADDRESS 0x08000000",
      "Flash layout constants changed: same consequences as for the linker layout.")

# --- runtime checks in the firmware and the bootloader ------------------------------------------------------
check("mcu-id-check", "FAIL", "radio/src/edgetx.cpp",
      r"#elif defined\(STM32F407xx\)\s+#define TARGET_IDCODE\s+0x413",
      "checkValidMCU(): a STM32F407xx build expects DBGMCU IDCODE 0x413 (what the F405 reports)",
      "The MCU check changed. The F405 on this board reports device ID 0x413 (measured over SWD); a build that "
      "expects anything else stops at the 'Wrong MCU' screen.")
check("fw-start-check", "FAIL", "radio/src/targets/common/arm/stm32/flash_driver.cpp",
      r"#if defined\(STM32F4\)\s+// Stack pointer in CCM or RAM\s+if \(\(block\[0\] & 0xFFFC0000\) != 0x10000000 "
      r"&& \(block\[0\] & 0xFFFC0000\) != 0x20000000\)",
      "isFirmwareStart(): the F4 bootloader accepts a firmware whose stack pointer is in CCM (0x1000xxxx) or SRAM",
      "The bootloader's firmware test changed: read it and update tools/check-image.py to the same rule, "
      "otherwise a new image may be refused by the bootloader (or the check may pass a bad one).")
check("bl-flash-check", "WARN", "radio/src/io/bootloader_flash.cpp",
      r"memcmp\(buffer \+ i, FLAVOUR, sizeof\(FLAVOUR\) - 1\).*?isBootloaderStart\(buffer\)",
      "'Flash bootloader' is offered for a .bin whose first 1024 bytes contain '<FLAVOUR>-' and the BOOT marker",
      "The rule that decides which file may be flashed as a bootloader changed: read it, update AGENTS.md.")
check("bl-skip", "WARN", "radio/src/bootloader/bin_fw_files.cpp",
      r"// skip bootloader in firmware\s+res = f_lseek\(&FlashFile, BOOTLOADER_SIZE\)",
      "bootloader 'Write Firmware' skips the first BOOTLOADER_SIZE bytes of the file (never rewrites itself)",
      "The bootloader's flashing code changed: read it and correct 'Update order' in AGENTS.md.")
check("bl-keys", "WARN", T + "board.h", r"#else\s+# define BOOTLOADER_KEYS\s+0x42",
      "bootloader entry on Taranis: trim mask 0x42 (both horizontal trims towards the centre at power-on)",
      "The key combination that enters the bootloader changed: correct AGENTS.md and tell the owner.")

# --- patch context and F4 side effects ----------------------------------------------------------------------
check("lcd-prescaler", "WARN", T + "hal.h",
      r"#if defined\(SSD1309_LCD\)\s+#define LCD_SPI_PRESCALER\s+SPI_CR1_BR_1\s+(?:#elif defined\(X9DP_F4_LCD_SLOW\)"
      r".*?)?#else\s+#define LCD_SPI_PRESCALER\s+0\s+#endif",
      "hal.h: LCD_SPI_PRESCALER is 0 by default (APB1 / 2 = 21 MHz on F4); the patch adds the 10.5 MHz fallback here",
      "The LCD SPI prescaler block moved. The main build does not need it (the screen is clean at 21 MHz on this "
      "radio); only the -lcdslow fallback does. Either redo that hunk or drop the fallback and say so.")
check("crsf-baud-limit", "WARN", "radio/src/telemetry/crossfire.h",
      r"defined\(STM32F4\).*?CROSSFIRE_MAX_EXTERNAL_BAUDRATE|CROSSFIRE_MAX_EXTERNAL_BAUDRATE.*?STM32F4",
      "crossfire.h limits the external CRSF baud rate on F4 (3.75M in v2.12.6); this radio is used at 1.87M",
      "The CRSF baud-rate table or its F4 limit changed: check that 1.87M still exists and what index it has "
      "(the owner's model stores an index, not a number).")
check("sample-mode", "WARN", "radio/src/gui/common/stdlcd/radio_hardware.cpp", r"STR_SAMPLE_MODE|SAMPLE_MODE",
      "the HARDWARE page still has 'Sample Mode' (Normal / OneBit) for the external module UART",
      "Not needed for the modified S.Port circuit, but the README mentions it: correct the text if it is gone.")

fails = [r for r in results if r["level"] == "FAIL"]
warns = [r for r in results if r["level"] == "WARN"]
if AS_JSON:
    print(json.dumps(results, indent=1))
else:
    for r in results:
        print("%-4s %-18s %s" % (r["level"], r["id"], r["what"]))
        if not r["ok"]:
            print("     -> %s: %s" % (r["file"], r["found"]))
            print("     -> %s" % r["if_not"])
    print("\n%d checks: %d passed, %d warnings, %d failed" % (
        len(results), len(results) - len(fails) - len(warns), len(warns), len(fails)))
sys.exit(2 if fails else 0)
