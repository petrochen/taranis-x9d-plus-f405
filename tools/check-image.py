#!/usr/bin/env python3
"""Check a built firmware image before it goes anywhere near the radio.

Usage: tools/check-image.py <x9dp-f405-...bin> [--version 2.12.6] [--compare <other.bin>]

The tests repeat what the bootloader and the firmware themselves test (EdgeTX v2.12.6 sources: isFirmwareStart()
and isBootloaderStart() in targets/common/arm/stm32/flash_driver.cpp, isBootloader() in io/bootloader_flash.cpp,
checkValidMCU() in edgetx.cpp) plus the memory layout of the stm32f40x linker script. They show that the file is
an F4 build for the x9d+ flavour with a bootloader in front. They do not show that it works: that needs the radio.
Exit code 0: no FAIL. Exit code 2: at least one FAIL. Only the Python standard library is used.
"""
import re
import struct
import sys

FLASH = 0x08000000
FLASH_SIZE = 0x100000  # STM32F405VG
BOOTLOADER_SIZE = 0x8000
FLAVOUR = b"x9d+"

if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
    sys.exit(__doc__)
path = sys.argv[1]
want = sys.argv[sys.argv.index("--version") + 1] if "--version" in sys.argv else None
other = sys.argv[sys.argv.index("--compare") + 1] if "--compare" in sys.argv else None
data = open(path, "rb").read()
fails = 0


def report(level, cid, text):
    global fails
    fails += level == "FAIL"
    print("%-4s %-16s %s" % (level, cid, text))


def test(cid, ok, text, level="FAIL"):
    report("PASS" if ok else level, cid, text)


def words(off, n=3):
    return struct.unpack_from("<%dI" % n, data, off)


def in_ccm_or_ram(sp):  # same mask as isFirmwareStart() for STM32F4
    return sp & 0xFFFC0000 in (0x10000000, 0x20000000)


test("size", BOOTLOADER_SIZE + 0x1000 < len(data) <= FLASH_SIZE,
     "%d bytes (%.1f%% of the 1 MB flash)" % (len(data), 100 * len(data) / FLASH_SIZE))
if len(data) <= BOOTLOADER_SIZE + 12:
    sys.exit(2)

# bootloader, file offset 0 -> 0x08000000
sp, reset, nmi = words(0)
test("bl-vectors", in_ccm_or_ram(sp) and FLASH < reset < FLASH + BOOTLOADER_SIZE and reset & 1
     and FLASH < nmi < FLASH + BOOTLOADER_SIZE,
     "bootloader: SP 0x%08x, reset 0x%08x (must lie in 0x08000000..0x08008000)" % (sp, reset))
boot = [i for i in range(0, 1024, 4) if data[i:i + 4] == b"BOOT"]
test("bl-marker", bool(boot),
     "'BOOT' marker on a 4-byte boundary in the first 1024 bytes: %s (isBootloaderStart)"
     % (", ".join("0x%x" % i for i in boot) or "none"))
flav = data[:1024].find(FLAVOUR)
test("bl-flavour", flav >= 0 and data[flav + len(FLAVOUR):flav + len(FLAVOUR) + 1] == b"-",
     "first '%s' in the first 1024 bytes is followed by '-' (isBootloader: 'Flash bootloader' is offered)"
     % FLAVOUR.decode())

# firmware, file offset 0x8000 -> 0x08008000
sp, reset, nmi = words(BOOTLOADER_SIZE)
end = FLASH + len(data)
test("fw-vectors", in_ccm_or_ram(sp) and FLASH + BOOTLOADER_SIZE < reset < end and reset & 1
     and FLASH + BOOTLOADER_SIZE < nmi < end,
     "firmware: SP 0x%08x, reset 0x%08x (isFirmwareStart; must lie in 0x08008000..0x%08x)" % (sp, reset, end))
test("fw-stack-ccm", sp & 0xFFFC0000 == 0x10000000,
     "firmware stack is in CCM RAM (0x1000xxxx): an F4 build. An F2 build has it at 0x2000xxxx")

# version strings
m = re.search(rb"edgetx-x9d\+-([0-9A-Za-z.\-]+)", data[:1024])
ver_bl = m.group(1).decode() if m else None
test("flavour-version", m is not None, "bootloader id string: %s" % (m.group(0).decode() if m else "not found"))
m = re.search(rb"EdgeTX Bootloader - v([0-9A-Za-z.\-]+)", data[:BOOTLOADER_SIZE])
test("bl-version", m is not None, "bootloader banner: %s" % (m.group(0).decode() if m else "not found"), "WARN")
fw_ids = sorted(set(x.decode() for x in re.findall(rb"edgetx-x9d\+-[0-9A-Za-z.\-]+", data[BOOTLOADER_SIZE:])))
test("fw-version", bool(fw_ids), "firmware id strings: %s" % (", ".join(fw_ids) or "not found"), "WARN")
if want:
    test("version-match", bool(ver_bl) and ver_bl.startswith(want),
         "version in the image is %s, expected %s" % (ver_bl, want))
wrong = sorted(set(x.decode() for x in re.findall(rb"edgetx-(x9d\+2019|x9d|x9e|x7|xlite)-", data)))
test("no-other-flavour", not wrong, "no other Taranis flavour string in the image%s"
     % (": found " + ", ".join(wrong) if wrong else ""))

# MCU id the firmware compares DBGMCU->IDCODE with: movw rX, #imm16 (Thumb-2, bytes 40 f2 <imm8> 4x)
fw = data[BOOTLOADER_SIZE:]
has413 = [m.start() + BOOTLOADER_SIZE for m in re.finditer(rb"\x40\xf2\x13[\x40-\x4f]", fw)]
has411 = [m.start() + BOOTLOADER_SIZE for m in re.finditer(rb"\x40\xf2\x11[\x40-\x4f]", fw)]
text = "constant 0x413 (F405/F407 id) loaded at %s; constant 0x411 (F205 id) at %s" % (
    ", ".join("0x%x" % o for o in has413[:4]) or "nowhere", ", ".join("0x%x" % o for o in has411[:4]) or "nowhere")
if has413 and not has411:
    report("PASS", "mcu-id", text)
elif has411 and not has413:
    report("FAIL", "mcu-id", text + ": this looks like an F2 build, it would stop at 'Wrong MCU'")
else:
    report("WARN", "mcu-id", text + ": the byte-pattern search is a heuristic and cannot tell here; "
           "check checkValidMCU() in the .elf disassembly")

if other:
    b = open(other, "rb").read()
    if len(b) != len(data):
        report("WARN", "compare", "sizes differ: %d and %d bytes" % (len(data), len(b)))
    else:
        diff = [i for i in range(len(data)) if data[i] != b[i]]
        report("INFO", "compare", "%d bytes differ from %s%s" % (
            len(diff), other, ": " + ", ".join("0x%x" % i for i in diff[:12]) if diff else ""))

print("\n%s: %s" % (path, "FAILED" if fails else "passed (file checks only, not a hardware test)"))
sys.exit(2 if fails else 0)
