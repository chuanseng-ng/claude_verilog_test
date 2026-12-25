"""Unit tests of tools/fw/flash_image.py and of its agreement with sw/bootrom/flashboot.S."""

from __future__ import annotations

import re
import struct
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "fw"))

import flash_image as fi  # type: ignore[import-not-found]  # noqa: E402

PAYLOAD = bytes(range(64))


def test_header_layout_and_crc() -> None:
    image = fi.build_image(0x2000, PAYLOAD, 0x2004)
    magic, version, load, length, entry, crc = fi.HEADER.unpack(image[:24])
    assert (magic, version, load, length, entry) == (fi.MAGIC, 1, 0x2000, 64, 0x2004)
    assert image[:4] == b"SFB1"
    assert crc == zlib.crc32(image[:20] + PAYLOAD)
    assert image[24:] == PAYLOAD


def test_maximum_program_fills_the_sram() -> None:
    assert fi.MAX_PROGRAM == 4096
    assert len(fi.build_image(0x2000, bytes(4096))) == 24 + 4096
    with pytest.raises(ValueError, match="length"):
        fi.build_image(0x2000, bytes(4097))


@pytest.mark.parametrize(
    "load, length, entry",
    [
        (0x1FFC, 16, 0x2000),
        (0x3000, 16, 0x3000),
        (0x2002, 16, 0x2004),
        (0x2000, 0, 0x2000),
        (0x2000, 3, 0x2000),
        (0x2FF0, 20, 0x2FF0),
        (0x2000, 16, 0x2010),
        (0x2000, 16, 0x1FFC),
        (0x2000, 16, 0x2002),
        (0x2000, 0xFFFFFFFF, 0x2000),
    ],
)
def test_refused_fields(load: int, length: int, entry: int) -> None:
    assert fi.header_fault(load, length, entry) is not None


def test_last_word_entry_is_accepted() -> None:
    assert fi.header_fault(0x2FF0, 16, 0x2FFC) is None


def test_two_slots() -> None:
    slot = fi.build_image(0x2000, PAYLOAD)
    both = fi.two_slots(slot)
    assert both[: len(slot)] == both[fi.SLOT_B :] == slot
    assert set(both[len(slot) : fi.SLOT_B]) == {0xFF}


def _elf(segments: list[tuple[int, bytes]], entry: int) -> bytes:
    phoff, phent = 52, 32
    offset = phoff + phent * len(segments)
    head = b"\x7fELF\x01\x01\x01" + bytes(9)
    head += struct.pack(
        "<HHIIIIIHHHHHH", 2, 243, 1, entry, phoff, 0, 0, 52, phent, len(segments), 0, 0, 0
    )
    table, body = b"", b""
    for addr, data in segments:
        table += struct.pack("<8I", 1, offset + len(body), addr, addr, len(data), len(data), 5, 4)
        body += data
    return head + table + body


def test_elf_segments_are_flattened(tmp_path: Path) -> None:
    elf = tmp_path / "a.elf"
    elf.write_bytes(_elf([(0x2000, b"\x11" * 8), (0x2010, b"\x22" * 4)], 0x2004))
    out = tmp_path / "a.flash"
    assert fi.main([str(elf), "-o", str(out)]) == 0
    payload = b"\x11" * 8 + bytes(8) + b"\x22" * 4
    assert out.read_bytes() == fi.build_image(0x2000, payload, 0x2004)


def test_cli_refuses_a_bad_load_address(tmp_path: Path) -> None:
    raw = tmp_path / "a.bin"
    raw.write_bytes(PAYLOAD)
    out = tmp_path / "a.flash"
    assert fi.main([str(raw), "--load", "0x1000", "-o", str(out)]) == 1
    assert fi.main([str(raw), "-o", str(out)]) == 1
    assert not out.exists()


def test_rom_source_uses_the_same_constants() -> None:
    text = (ROOT / "sw/bootrom/flashboot.S").read_text()
    define = dict(re.findall(r"^#define (\w+)\s+(0x[0-9A-Fa-f]+|\d+)", text, re.M))
    for name, value in (
        ("HDR_MAGIC", fi.MAGIC),
        ("HDR_VERSION", fi.VERSION),
        ("SRAM_LO", fi.SRAM_LO),
        ("SRAM_HI", fi.SRAM_HI),
        ("SLOT_B", fi.SLOT_B),
    ):
        assert int(define[name], 0) == value, name


def test_register_only_stages_use_no_stack() -> None:
    """The program may fill the SRAM, so nothing before its start may push to a stack."""
    dis = (ROOT / "sw/bootrom/prebuilt/boot_rom.dis").read_text()
    rom = dis[dis.index("<_rom_entry>:") : dis.index("<_start>:")]
    assert "<flash_boot>:" in rom
    assert re.findall(r"\bsp\b", rom) == []
