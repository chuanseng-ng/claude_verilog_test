"""Contents of rtl/soc/boot_rom.sv in the layout configuration (__pnr__ and BOOT_ROM_IMAGE).

The expected words come from sw/bootrom/prebuilt/boot_rom.hex, not from the generated RTL.
Nothing loads the ROM here: the test sees only what the RTL holds by itself.

Doc: ds:ch:mod-boot
"""

# cocotb.test() is a class decorator; pylint reads it as a call with a missing argument.
# pylint: disable=no-value-for-parameter

from pathlib import Path

import cocotb
from axi4_fabric_bfm import OKAY, AxiMaster
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

_ROOT = Path(__file__).resolve().parents[3]
HEX = _ROOT / "sw" / "bootrom" / "prebuilt" / "boot_rom.hex"
ROM_BASE = 0x0000_1000
DEPTH = 1024
BURST = 256


def _image() -> list[int]:
    words = [int(line, 16) for line in HEX.read_text().split()]
    assert len(words) == DEPTH, f"{HEX.name} has {len(words)} words"
    return words


async def _setup(dut) -> AxiMaster:
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    master = AxiMaster(dut, "s_", dut.clk)
    dut.rst_n.value = 0
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    for _ in range(2):
        await RisingEdge(dut.clk)
    return master


async def _check(master: AxiMaster, first: int, beats: int, image: list[int]) -> None:
    t = await master.read(ROM_BASE + 4 * first, beats)
    assert t.resps == [OKAY] * beats
    bad = [(first + k, got) for k, got in enumerate(t.data) if got != image[first + k]]
    assert not bad, f"{len(bad)} words differ, first: word {bad[0][0]} = 0x{bad[0][1]:08x}"


@cocotb.test()
async def test_every_word_equals_the_image(dut):
    """Word i, read at 0x1000 + 4 i, is line i of the hex file, for all 1024 words."""
    image = _image()
    master = await _setup(dut)
    for first in range(0, DEPTH, BURST):
        await _check(master, first, BURST, image)


@cocotb.test()
async def test_single_reads_in_reverse_order_and_after_a_write(dut):
    """Single reads do not depend on the address before them; a write changes nothing."""
    image = _image()
    master = await _setup(dut)
    await master.write(ROM_BASE, [0xFFFF_FFFF] * 4)
    for i in (DEPTH - 1, 743, 742, 512, 511, 33, 32, 31, 3, 2, 1, 0):
        await _check(master, i, 1, image)
