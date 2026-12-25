"""
test_boot_rom_flash.py -- SPI flash boot of the ASIC boot ROM image on the RTL SoC.

The image is loaded into u_boot_rom.mem and a serial NOR model (spi_flash_model.py) sits on the SPI
pins. The flash images come from tools/fw/flash_image.py. The loaded programs are hand-encoded: each
shows the SPI register state and the last word of its own image on gpio_out_o. A bad image must end
in the UART loader with gpio_out_o untouched.

Most tests move mcycle forward during the fixed waits of the loader. The first test and the
maximum-size test keep the real waits.

Doc: ds:mod:spi-controller
"""

import struct
import sys
import zlib
from pathlib import Path

import cocotb
from cocotb.triggers import ClockCycles, Edge, FallingEdge, RisingEdge, with_timeout
from cocotb.utils import get_sim_time

_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(_ROOT / "tools" / "fw"))

import flash_image as fi  # noqa: E402
import test_boot_rom_image as bi  # noqa: E402  (a module import: its tests are not collected)
import test_uart_boot as ub  # noqa: E402
from spi_flash_model import SpiFlash  # noqa: E402

STRAP_UART = 0x5A3 << 20
SPI_AT_JUMP = 0x010C0000  # CS_CTRL 1, STATUS tx_empty | rx_empty, CLK_DIV 0, CTRL 0
MARKER = 0xB007C0DE
WAKE_CYCLES = 10_000  # must match flashboot.S


def _lui(rd: int, imm20: int) -> int:
    return (imm20 & 0xFFFFF) << 12 | rd << 7 | 0x37


def _itype(op: int, f3: int, rd: int, rs1: int, imm: int) -> int:
    return (imm & 0xFFF) << 20 | rs1 << 15 | f3 << 12 | rd << 7 | op


def _lw(rd: int, rs1: int, imm: int) -> int:
    return _itype(0x03, 2, rd, rs1, imm)


def _addi(rd: int, rs1: int, imm: int) -> int:
    return _itype(0x13, 0, rd, rs1, imm)


def _slli(rd: int, rs1: int, sh: int) -> int:
    return _itype(0x13, 1, rd, rs1, sh)


def _sw(rs2: int, rs1: int, imm: int) -> int:
    return (imm >> 5) << 25 | rs2 << 20 | rs1 << 15 | 2 << 12 | (imm & 31) << 7 | 0x23


def _or(rd: int, rs1: int, rs2: int) -> int:
    return rs2 << 20 | rs1 << 15 | 6 << 12 | rd << 7 | 0x33


def program(size: int = 0, load: int = 0x2000, offset: int = 0, dirty_spi: bool = False) -> bytes:
    """Return `size` bytes (0 = smallest): code at `offset`, the marker in the last word."""
    gpio, spi = 6, 28
    code = [_lui(gpio, 0x2000A), _addi(7, 0, -1), _sw(7, gpio, 8), _lui(spi, 0x20003)]
    code += [_lw(10, spi, 0x0C), _lw(11, spi, 0x10), _lw(12, spi, 0x14), _lw(13, spi, 0x08)]
    code += [_slli(11, 11, 8), _slli(13, 13, 16), _slli(12, 12, 24)]
    code += [_or(10, 10, 11), _or(10, 10, 12), _or(10, 10, 13), _sw(10, gpio, 4)]
    tail = [_sw(14, gpio, 4)]
    if dirty_spi:  # leave the block enabled, mode 3, loopback, selected, with bytes queued
        tail += [_addi(5, 0, 0x17), _sw(5, spi, 0x0C), _sw(0, spi, 0x14)]
        tail += [_sw(0, spi, 0), _sw(0, spi, 0), _sw(0, spi, 0)]
    tail += [0x0000006F]  # j .
    size = size or offset + 4 * (len(code) + 2 + len(tail) + 1)
    last = load + size - 4
    code += [_lui(14, (last + 0x800) >> 12), _lw(14, 14, ((last & 0xFFF) ^ 0x800) - 0x800)]
    body = b"".join(struct.pack("<I", w) for w in code + tail)
    filler = bytes((i * 151 + 7) & 0xFF for i in range(size))
    out = bytearray(filler)
    out[offset : offset + len(body)] = body
    out[size - 4 :] = struct.pack("<I", MARKER)
    assert len(out) == size
    return bytes(out)


def slot(payload: bytes, load: int = 0x2000, offset: int = 0) -> bytes:
    return fi.build_image(load, payload, load + offset)


def flip(data: bytes, byte: int, bit: int = 0) -> bytes:
    out = bytearray(data)
    out[byte] ^= 1 << bit
    return bytes(out)


async def _fast_forward(dut, flash):
    """Add to mcycle while the loader is in a fixed wait (no new SPI frame)."""
    mcycle = dut.u_soc.u_cpu.u_core.u_csr.mcycle_q
    while True:
        before = len(flash.commands)
        await ClockCycles(dut.clk_i, 1_000)
        if len(flash.commands) == before and int(dut.spi_cs_n_o.value):
            await FallingEdge(dut.cpu_clk_i)
            mcycle.value = int(mcycle.value) + 40_000


class Boot:
    def __init__(self, env, pins, flash, tasks):
        self.env, self.pins, self.flash, self.tasks = env, pins, flash, tasks

    def stop_fast_forward(self):
        for task in self.tasks:
            task.kill()
        self.tasks = []

    def kill(self):
        self.stop_fast_forward()
        self.flash.kill()
        self.pins.kill()


async def boot(dut, contents, *, gpio_in=0, cpu_period_ns=ub.CLK_PERIOD_NS, fast=True, **flash_kw):
    env, pins = await bi.boot(dut, gpio_in, cpu_period_ns)
    flash = SpiFlash(dut, contents, clk_period_ns=ub.CLK_PERIOD_NS, **flash_kw)
    tasks = [cocotb.start_soon(_fast_forward(dut, flash))] if fast else []
    return Boot(env, pins, flash, tasks)


async def wait_pins(dut, b: Boot, n: int, max_cycles: int = 1_500_000) -> None:
    waited = 0
    while len(b.pins.seq) < n:
        await ClockCycles(dut.clk_i, 500)
        waited += 500
        assert waited <= max_cycles, f"pins {b.pins.seq}, commands {b.flash.commands}"


async def expect_program(dut, b: Boot, marker: int = MARKER) -> None:
    await wait_pins(dut, b, 2)
    assert b.pins.seq[:2] == [SPI_AT_JUMP, marker], [f"{v:08x}" for v in b.pins.seq]
    assert bytes(b.env.rx) == b"", "the UART loader ran"
    assert int(dut.spi_cs_n_o.value) == 1 and int(dut.spi_sclk_o.value) == 0


async def expect_uart_loader(dut, b: Boot) -> int:
    """Check banner, no program run and SPI in reset state; return the banner start cycle."""
    await with_timeout(FallingEdge(dut.uart_tx_o), 4_000_000, "ns")
    banner_cycle = b.pins.cycles(get_sim_time("ns"))
    b.stop_fast_forward()  # the loader's receive timeout also counts mcycle
    await bi.expect_banner(b.env)
    assert b.pins.seq == [], f"a program ran: {[f'{v:08x}' for v in b.pins.seq]}"
    assert int(dut.spi_cs_n_o.value) == 1 and int(dut.spi_sclk_o.value) == 0
    regs = dut.u_soc.u_spi.regs_o
    assert int(regs[3].value) == 0 and int(regs[4].value) == 0, "SPI block left configured"
    return banner_cycle


@cocotb.test()
async def test_good_flash_boots_with_real_waits(dut):
    b = await boot(dut, {0: slot(program())}, fast=False)
    try:
        await expect_program(dut, b)
        dut._log.info(
            "%d-byte program: first pin write %d clk_i cycles after reset release",
            len(program()),
            b.pins.cycles(b.pins.t_first),
        )
        assert b.flash.commands == [0xFF, 0xAB, 0xE9, 0x05, 0x03], b.flash.commands
        assert b.flash.min_half_cycles >= 8, "SCLK faster than SPI_CLK_DIV = 7"
        assert b.flash.wake_gap_cycles >= WAKE_CYCLES, b.flash.wake_gap_cycles
        assert b.flash.reads == [[0, 24 + len(program())]], b.flash.reads
    finally:
        b.kill()


@cocotb.test()
async def test_other_load_address_and_entry(dut):
    payload = program(load=0x2800, offset=64)
    b = await boot(dut, {0: slot(payload, 0x2800, 64)})
    try:
        await expect_program(dut, b)
    finally:
        b.kill()


@cocotb.test()
async def test_no_flash_goes_to_the_uart_loader(dut):
    for level in (0, 1):
        b = await boot(dut, {}, absent_level=level)
        try:
            await expect_uart_loader(dut, b)
            resp = await b.env.cmd(ub.ul.CMD_INFO)
            assert resp.ok and resp.payload == ub.good_info_payload(), f"INFO {resp}"
        finally:
            b.kill()


@cocotb.test()
async def test_blank_flash(dut):
    b = await boot(dut, {})
    try:
        await expect_uart_loader(dut, b)
        assert b.flash.reads == [[0, 4], [fi.SLOT_B, 4], [0, 4], [fi.SLOT_B, 4]], b.flash.reads
    finally:
        b.kill()


def bad_header(magic=fi.MAGIC, version=1, load=0x2000, length=None, entry=None) -> bytes:
    """An image whose CRC is right, so that only the field check can refuse it."""
    payload = program()
    length = len(payload) if length is None else length
    entry = load if entry is None else entry
    head = struct.pack("<5I", magic, version, load, length, entry & 0xFFFFFFFF)
    data = (payload + b"\xff" * 4096)[: min(length, 4096)]
    return head + struct.pack("<I", zlib.crc32(head + data)) + data


@cocotb.test()
async def test_bad_header_fields_are_refused_before_the_copy(dut):
    n = len(program())
    cases = [  # (image, bytes that the loader reads before it refuses)
        (bad_header(magic=fi.MAGIC ^ 1), 4),
        (bad_header(version=2), 8),
        (bad_header(load=0x1FFC), 24),
        (bad_header(load=0x3000), 24),
        (bad_header(load=0x2002, entry=0x2004), 24),
        (bad_header(length=0), 24),
        (bad_header(length=3), 24),
        (bad_header(load=0x2FF0, length=20), 24),
        (bad_header(length=0xFFFFFFFF), 24),
        (bad_header(entry=0x1FFC), 24),
        (bad_header(entry=0x2000 + n), 24),
        (bad_header(entry=0x2002), 24),
    ]
    for first in range(0, len(cases), 4):
        group = cases[first : first + 4]
        b = await boot(dut, lambda read, g=group: {0: g[read][0], fi.SLOT_B: g[read][0]})
        try:
            await expect_uart_loader(dut, b)
            got = b.flash.bytes_read()
            assert got == [c[1] for c in group], f"cases {first}..: read {got}"
            assert ub.sram_bytes(dut, 0x2000, 64) == bytes(64), "something was copied"
        finally:
            b.kill()


@cocotb.test()
async def test_one_flipped_bit_is_refused_by_the_crc(dut):
    payload = program(size=128, offset=8)
    good = slot(payload, offset=8)  # entry 0x2008: each flipped header below stays legal
    cases = [
        flip(good, 24 + 101, 3),  # payload
        flip(good, 16, 2),  # header: entry + 4, still a legal value
        flip(good, 8, 2),  # header: load + 4, still a legal value
        flip(good, 21, 7),  # the CRC field
    ]
    b = await boot(dut, lambda read: {0: cases[read], fi.SLOT_B: cases[read]})
    try:
        await expect_uart_loader(dut, b)
        assert b.flash.bytes_read() == [24 + len(payload)] * 4, "each copy must reach the CRC"
    finally:
        b.kill()


@cocotb.test()
async def test_second_slot_and_retry(dut):
    good, bad = slot(program()), flip(slot(program()), 40)
    b = await boot(dut, {0: bad, fi.SLOT_B: good})
    try:
        await expect_program(dut, b)
        assert [r[0] for r in b.flash.reads] == [0, fi.SLOT_B]
    finally:
        b.kill()
    # Slot A reads wrong once, slot B is blank: the second pass reads slot A again.
    b = await boot(dut, lambda read: {0: bad if read == 0 else good})
    try:
        await expect_program(dut, b)
        assert [r[0] for r in b.flash.reads] == [0, fi.SLOT_B, 0]
    finally:
        b.kill()


@cocotb.test()
async def test_uart_strap_wins_over_a_valid_flash(dut):
    b = await boot(dut, {0: slot(program())}, gpio_in=STRAP_UART | 0xF_FFFF)
    try:
        cycles = await expect_uart_loader(dut, b)
        dut._log.info("UART strap: banner start %d clk_i cycles after reset release", cycles)
        assert b.flash.commands == [], "the flash was touched"
    finally:
        b.kill()
    b = await boot(dut, {0: slot(program())}, gpio_in=STRAP_UART ^ (1 << 24))
    try:
        await expect_program(dut, b)
    finally:
        b.kill()


@cocotb.test()
async def test_selftest_strap_with_a_valid_flash(dut):
    b = await boot(dut, {0: slot(program())}, gpio_in=bi.STRAP, fast=False)
    try:
        await ClockCycles(dut.clk_i, 6_000)
        await bi.expect_banner(b.env)
        assert b.pins.seq == bi.expected_pins(), [f"{v:05x}" for v in b.pins.seq]
        assert b.flash.commands == [], "the flash was touched"
    finally:
        b.kill()


@cocotb.test()
async def test_flash_left_in_a_state_by_a_warm_reset(dut):
    """Deep power-down, continuous read and 4-byte address mode together."""
    b = await boot(dut, {0: slot(program())}, asleep=True, four_byte=True)
    try:
        await expect_program(dut, b)
    finally:
        b.kill()
    b = await boot(dut, {0: slot(program())}, continuous=True)
    try:
        await expect_program(dut, b)
    finally:
        b.kill()


@cocotb.test()
async def test_busy_flash_is_waited_for(dut):
    b = await boot(dut, {0: slot(program())}, busy_cycles=80_000)
    try:
        await expect_program(dut, b)
        assert b.flash.commands.count(0x05) > 1, b.flash.commands
    finally:
        b.kill()


@cocotb.test()
async def test_flash_busy_for_ever_ends_in_the_uart_loader(dut):
    b = await boot(dut, {0: slot(program())}, busy_cycles=-1)
    try:
        while b.flash.commands.count(0x05) < 3:
            await ClockCycles(dut.clk_i, 500)
        await FallingEdge(dut.cpu_clk_i)
        mcycle = dut.u_soc.u_cpu.u_core.u_csr.mcycle_q
        mcycle.value = int(mcycle.value) + 0x800_0000  # WIP_CYCLES
        await expect_uart_loader(dut, b)
        assert 0x03 not in b.flash.commands, "READ sent to a busy flash"
    finally:
        b.kill()


@cocotb.test()
async def test_cpu_only_reset_with_a_dirty_spi_block(dut):
    """cpu_rst_n_i alone leaves the SPI block as the program left it. The loader recovers."""
    b = await boot(dut, {0: slot(program(dirty_spi=True))})
    try:
        await wait_pins(dut, b, 2)  # expect_program does not fit: this program selects the flash
        await ClockCycles(dut.clk_i, 2_000)
        assert int(dut.spi_cs_n_o.value) == 0, "the program did not dirty the block"
        dut.cpu_rst_n_i.value = 0
        await ClockCycles(dut.clk_i, 20)
        dut.cpu_rst_n_i.value = 1
        await wait_pins(dut, b, 4)
        assert b.pins.seq == [SPI_AT_JUMP, MARKER] * 2, [f"{v:08x}" for v in b.pins.seq]
    finally:
        b.kill()


@cocotb.test()
async def test_clock_ratios(dut):
    """The CPU clock slower and faster than the fabric clock."""
    for cpu_period_ns in (5, 1):
        b = await boot(dut, {0: slot(program(size=256))}, cpu_period_ns=cpu_period_ns)
        try:
            await expect_program(dut, b)
            assert b.flash.min_half_cycles >= 8
        finally:
            b.kill()


@cocotb.test()
async def test_maximum_size_program(dut):
    """4096 bytes fill the SRAM. The time from reset to the program's entry is logged."""
    payload = program(size=fi.MAX_PROGRAM)
    b = await boot(dut, {0: slot(payload)}, fast=False)
    try:
        while not (b.flash.reads and int(dut.spi_cs_n_o.value)):
            await Edge(dut.spi_cs_n_o)
        t_read = get_sim_time("ns")
        regs = dut.u_soc.u_spi.regs_o
        # The loader resets the SPI block after the CRC, just before the jump. Poll coarsely up to
        # there: the CRC of 4 KB takes many cycles.
        for _ in range(200_000):
            await ClockCycles(dut.clk_i, 10)
            if int(regs[4].value) == 0:
                break
        else:
            sram = ub.sram_bytes(dut, 0x2000, fi.MAX_PROGRAM)
            wrong = [i for i, (x, y) in enumerate(zip(sram, payload)) if x != y]
            raise AssertionError(
                f"no jump: reads {b.flash.reads}, {len(wrong)} SRAM bytes differ "
                f"(first at {wrong[:4]})"
            )
        for _ in range(2_000):
            await RisingEdge(dut.clk_i)
            if int(dut.commit_valid_o.value) and int(dut.commit_pc_o.value) == 0x2000:
                break
        else:
            raise AssertionError("entry not reached after the SPI reset")
        t_entry = get_sim_time("ns")
        await expect_program(dut, b)
        assert b.flash.reads == [[0, 24 + 4096]], b.flash.reads
        assert ub.sram_bytes(dut, 0x2FC0, 64) == payload[-64:]
        cycles = b.pins.cycles(t_entry)
        dut._log.info(
            "4096-byte program: %d clk_i cycles from reset release to its first instruction "
            "(%.2f ms at 40 MHz); %d of them after the flash read",
            cycles,
            cycles / 40_000,
            int((t_entry - t_read) / ub.CLK_PERIOD_NS),
        )
    finally:
        b.kill()
