#!/usr/bin/env python3
"""Make and check the boot ROM image of the ASIC SoC (AES self-test, SPI flash boot, UART loader).

The image is sw/bootrom/prebuilt/boot_rom.hex: exactly ROM_WORDS lines, one 32-bit word each, word
i at byte address ROM_BASE + 4 * i, unused words zero. A manifest next to it holds the SHA-256 of
every source that can change the image, of the image and of its listing.

  write   make the image and the manifest from a fresh boot_rom.bin  (make -C sw/bootrom prebuilt)
  check   standard library only: the sources and the image match the manifest
  verify  check, then compare with a fresh boot_rom.bin              (make -C sw/bootrom check)

Exit 0 = pass, 1 = stale or malformed, 2 = a file is missing.

Doc: um:guide:key-documentation
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PREBUILT = ROOT / "sw/bootrom/prebuilt"
HEX = PREBUILT / "boot_rom.hex"
DIS = PREBUILT / "boot_rom.dis"
MANIFEST = PREBUILT / "boot_rom.manifest.json"
# Everything that can change the image. Add each new input of the build here.
SOURCES = (
    "sw/bootrom/selftest.S",
    "sw/bootrom/flashboot.S",
    "sw/bootrom/Makefile",
    "sw/bootloader/uart_boot.c",
    "sw/bootloader/crt0.S",
    "sw/bootloader/bootloader.ld.in",
    "sw/bootloader/bl_config.h",
    "sw/bootloader/uart_boot_proto.h",
    "tools/fw/boot_rom_image.py",
)
ROM_WORDS = 1024  # boot_rom MEM_WORDS
ROM_BASE = 0x1000
WORD = re.compile(r"^[0-9a-f]{8}$")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def image_hex(binary: bytes) -> str:
    """Return the $readmemh text of `binary`, padded with zero words to the ROM size."""
    if not 0 < len(binary) <= 4 * ROM_WORDS:
        raise ValueError(f"image of {len(binary)} bytes, the boot ROM holds 1..{4 * ROM_WORDS}")
    data = binary + bytes(4 * ROM_WORDS - len(binary))
    words = (int.from_bytes(data[i : i + 4], "little") for i in range(0, len(data), 4))
    return "".join(f"{w:08x}\n" for w in words)


def check() -> list[str]:
    """Return the faults of the committed image; an empty list means it is good."""
    man = json.loads(MANIFEST.read_text())
    bad = [
        f"source changed since the image was built: {p}"
        for p in SOURCES
        if man["sources"].get(p) != sha256(ROOT / p)
    ]
    extra = sorted(set(man["sources"]) - set(SOURCES))
    bad += [f"manifest lists a source that is not tracked: {p}" for p in extra]
    if man["hex_sha256"] != sha256(HEX):
        bad.append(f"{HEX.name} does not match the manifest hash")
    if man["dis_sha256"] != sha256(DIS):
        bad.append(f"{DIS.name} does not match the manifest hash")
    lines = HEX.read_text().splitlines()
    if len(lines) != ROM_WORDS or not all(WORD.match(ln) for ln in lines):
        bad.append(f"{HEX.name} is not {ROM_WORDS} lines of 8 lowercase hex digits")
    elif any(int(ln, 16) for ln in lines[(man["bin_bytes"] + 3) // 4 :]):
        bad.append(f"{HEX.name} has data after byte {man['bin_bytes']}")
    return bad


def write(binp: Path, disp: Path) -> None:
    binary = binp.read_bytes()
    PREBUILT.mkdir(parents=True, exist_ok=True)
    HEX.write_text(image_hex(binary))
    # The first lines of an objdump listing name the input file path, so drop them.
    listing = disp.read_text()
    DIS.write_text(listing[listing.index("Disassembly of section") :])
    gcc = ["riscv32-none-elf-gcc", "--version"]
    tool = subprocess.run(gcc, capture_output=True, text=True, check=False)
    man = {
        "image": str(HEX.relative_to(ROOT)),
        "generator": "make -C sw/bootrom prebuilt   (tools/fw/boot_rom_image.py write)",
        "rom_base": f"0x{ROM_BASE:08x}",
        "words": ROM_WORDS,
        "bin_bytes": len(binary),
        "free_bytes": 4 * ROM_WORDS - len(binary),
        "hex_sha256": sha256(HEX),
        "dis_sha256": sha256(DIS),
        "toolchain": (tool.stdout.splitlines() or ["unknown"])[0],
        "sources": {p: sha256(ROOT / p) for p in SOURCES},
    }
    MANIFEST.write_text(json.dumps(man, indent=2) + "\n")
    print(f"wrote {man['image']}: {len(binary)} of {4 * ROM_WORDS} bytes used")
    print(f"sha256 {man['hex_sha256']}")


def main(argv: list[str] | None = None) -> int:
    raw = argparse.RawDescriptionHelpFormatter
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=raw)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    w = sub.add_parser("write")
    w.add_argument("--bin", required=True, type=Path)
    w.add_argument("--dis", required=True, type=Path)
    v = sub.add_parser("verify")
    v.add_argument("--bin", required=True, type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "write":
        write(a.bin, a.dis)
        return 0
    for p in (HEX, DIS, MANIFEST):
        if not p.is_file():
            print(f"missing {p}: run `make -C sw/bootrom prebuilt`")
            return 2
    bad = check()
    if not bad and a.cmd == "verify" and image_hex(a.bin.read_bytes()) != HEX.read_text():
        bad = [f"{HEX.name} differs from a fresh build"]
    if bad:
        print("boot ROM image is stale or malformed:")
        for b in bad:
            print("  -", b)
        return 1
    print(f"boot ROM image OK, sha256 {sha256(HEX)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
