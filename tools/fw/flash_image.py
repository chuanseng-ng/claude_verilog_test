#!/usr/bin/env python3
"""Make an SPI flash image that the ASIC boot ROM can start (sw/bootrom/flashboot.S).

Header, 6 little-endian words, then the payload:
  magic "SFB1", version 1, load address, length, entry, CRC-32 over the first 5 words + payload.

  flash_image.py app.elf -o app.flash                   # one slot; write it to flash address 0
  flash_image.py app.bin --load 0x2000 -o app.flash     # raw binary
  flash_image.py app.elf --ab -o app.flash              # both slots: A at 0, B at 0x10000

The program starts with no stack and no UART set-up. It can use the whole SRAM.

Doc: um:guide:key-documentation
"""

from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from uart_load import load_elf  # type: ignore[import-not-found]  # noqa: E402

MAGIC = 0x31424653  # "SFB1"
VERSION = 1
SRAM_LO = 0x2000
SRAM_HI = 0x3000
MAX_PROGRAM = SRAM_HI - SRAM_LO
SLOT_B = 0x10000
HEADER = struct.Struct("<6I")


def header_fault(load: int, length: int, entry: int) -> str | None:
    """Return why the boot ROM would refuse these fields, or None."""
    if load % 4 or not SRAM_LO <= load < SRAM_HI:
        return f"load address 0x{load:x} is not a word address in SRAM"
    if not 4 <= length <= SRAM_HI - load:
        return f"length {length} is outside 4..{SRAM_HI - load} for load 0x{load:x}"
    if entry % 4 or not load <= entry <= load + length - 4:
        return f"entry 0x{entry:x} is not a word inside the program"
    return None


def pack(load: int, payload: bytes, entry: int) -> bytes:
    """Return header + payload. No field check: the tests build refused images with this."""
    head = struct.pack("<5I", MAGIC, VERSION, load, len(payload), entry)
    return head + struct.pack("<I", zlib.crc32(head + payload)) + payload


def build_image(load: int, payload: bytes, entry: int | None = None) -> bytes:
    """Return one slot image; raise ValueError for fields that the boot ROM refuses."""
    entry = load if entry is None else entry
    fault = header_fault(load, len(payload), entry)
    if fault:
        raise ValueError(fault)
    return pack(load, payload, entry)


def two_slots(slot: bytes) -> bytes:
    """Return a flash image with `slot` at both slot addresses, the gap erased (0xFF)."""
    return slot + b"\xff" * (SLOT_B - len(slot)) + slot


def flatten(data: bytes) -> tuple[int, bytes, int]:
    """Return (load, payload, entry) of an ELF; gaps between its segments are zero."""
    segs, entry = load_elf(data)
    lo = min(s.addr for s in segs)
    hi = max(s.addr + len(s.data) for s in segs)
    if hi - lo > MAX_PROGRAM:
        raise ValueError(f"ELF spans {hi - lo} bytes, the SRAM holds {MAX_PROGRAM}")
    image = bytearray(hi - lo)
    for s in segs:
        image[s.addr - lo : s.addr - lo + len(s.data)] = s.data
    return lo, bytes(image), entry


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("program", type=Path, help="ELF file, or a raw binary with --load")
    ap.add_argument("-o", "--output", required=True, type=Path)
    ap.add_argument("--load", type=lambda s: int(s, 0), help="load address of a raw binary")
    ap.add_argument("--entry", type=lambda s: int(s, 0), help="entry (default: ELF entry or load)")
    ap.add_argument("--ab", action="store_true", help="put the image in slot A and slot B")
    a = ap.parse_args(argv)
    try:
        data = a.program.read_bytes()
        if data[:4] == b"\x7fELF":
            if a.load is not None:
                raise ValueError("--load is for raw binaries: the ELF has its own addresses")
            load, payload, entry = flatten(data)
        else:
            if a.load is None:
                raise ValueError("a raw binary needs --load")
            load, payload, entry = a.load, data, a.load
        image = build_image(load, payload, entry if a.entry is None else a.entry)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    a.output.write_bytes(two_slots(image) if a.ab else image)
    print(f"{a.output}: load 0x{load:x}, {len(payload)} of {MAX_PROGRAM} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
