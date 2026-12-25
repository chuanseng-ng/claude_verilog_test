"""
test_boot_rom_image.py -- the ASIC boot ROM image (sw/bootrom) on the RTL SoC.

The committed image sw/bootrom/prebuilt/boot_rom.hex is loaded into u_boot_rom.mem. With the make
variable BOOT_ROM_ARM=image the ROM is the synthesis arm instead: nothing is loaded and the CPU
starts from the constants of boot_rom_image. Checked:

  * boot with no flash (MISO low) and no self-test strap: the UART bootloader answers, loads a
    program and jumps to it, gpio_out_o and gpio_oe_o stay 0 and the AES key stays unwritten;
  * strap set: gpio_out_o shows every AES-128 ciphertext word in order with a strobe, then done and
    pass, the key and round-key registers are 0, and the bootloader starts after the test;
  * negative controls: a stuck bit in key_q, rk_q or the AES state changes the pin sequence and
    gives no pass.

The expected pin sequence comes from the reference model, not from the table in selftest.S.

Doc: ds:mod:crypto-accel
"""

import os
import sys
from pathlib import Path

import cocotb
from cocotb.triggers import ClockCycles, Edge, FallingEdge, with_timeout
from cocotb.utils import get_sim_time

_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(_ROOT / "tb" / "models"))

import aes128_model as aes  # noqa: E402
import test_uart_boot as ub  # noqa: E402  (a module import, so cocotb collects none of its tests here)
from soc_clocks import drive_soc_reset, start_soc_clocks  # noqa: E402
from sram_backdoor import sram_mem  # noqa: E402

HEX = _ROOT / "sw" / "bootrom" / "prebuilt" / "boot_rom.hex"
BUILT_IN = os.environ.get("BOOT_ROM_IMAGE") == "1"  # set by BOOT_ROM_ARM=image
ASIC_DIV = 21  # the divisor that the image programs for its UART clock
STRAP = 0xA5C << 20
PIN_OE = 0x7FFFF
STROBE = 1 << 16
DONE = 1 << 17
PASS = 1 << 18

_KEY = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")  # FIPS-197 Appendix B
_BLOCK = bytes.fromhex("3243f6a8885a308d313198a2e0370734")


def _inv(b: bytes) -> bytes:
    return bytes(x ^ 0xFF for x in b)


VECTORS = ((_KEY, _BLOCK), (_inv(_KEY), _inv(_BLOCK)), (bytes(16), bytes(16)))


def expected_pins() -> list[int]:
    """Return each gpio_out_o value of a passing self-test, in order."""
    seq = []
    for key, block in VECTORS:
        ct = aes.encrypt_block(key, block)
        for i in range(0, 16, 2):
            strobe = 0 if len(seq) & 1 else STROBE
            seq.append(int.from_bytes(ct[i : i + 2], "big") | strobe)
    seq.append(seq[-1] | DONE | PASS)
    return seq


class Pins:
    """Every change of gpio_out_o, and the time of the first one and of `done`."""

    def __init__(self, dut):
        self.dut = dut
        self.seq: list[int] = []
        self.t_release = 0
        self.t_first = 0
        self.t_done = 0
        self.tasks = [cocotb.start_soon(self._changes())]

    async def _changes(self):
        while True:
            await Edge(self.dut.gpio_out_o)
            v = int(self.dut.gpio_out_o.value)
            self.seq.append(v)
            self.t_first = self.t_first or get_sim_time("ns")
            if v & DONE and not self.t_done:
                self.t_done = get_sim_time("ns")

    def cycles(self, t: float) -> int:
        return int((t - self.t_release) / ub.CLK_PERIOD_NS)

    def kill(self):
        for task in self.tasks:
            task.kill()


def load_rom(dut) -> None:
    """Put the image into the ROM array; with BOOT_ROM_ARM=image, check that there is no array."""
    u_rom = dut.u_soc.u_boot_rom
    if BUILT_IN:
        assert not hasattr(u_rom, "mem"), "BOOT_ROM_ARM=image, but the build has a ROM array"
        return
    rom = u_rom.mem
    words = ub._hex_words(HEX)
    assert len(words) == len(rom), "the image must fill the boot ROM"
    for i, w in enumerate(words):
        rom[i].value = w


async def boot(dut, gpio_in: int, cpu_period_ns: int = ub.CLK_PERIOD_NS) -> tuple[ub.Env, Pins]:
    """Load the image, hold reset with the strap applied, then release it.

    No per-cycle commit monitor runs: it would dominate the simulation time.
    """
    ub._kill_active_tasks()
    drive_soc_reset(dut, True)
    for name in ("apb_paddr_i", "apb_psel_i", "apb_penable_i", "apb_pwrite_i", "apb_pwdata_i"):
        getattr(dut, name).value = 0
    dut.uart_rx_i.value = 1
    dut.spi_miso_i.value = 0
    dut.gpio_in_i.value = gpio_in
    load_rom(dut)
    mem = sram_mem(dut)
    for i in range(len(mem)):
        mem[i].value = 0
    ub._active_tasks.extend(start_soc_clocks(dut, ub.CLK_PERIOD_NS, cpu_period_ns))
    await ClockCycles(dut.clk_i, 8)  # gpio_out_o is at its reset value before the monitor starts
    env = ub.Env(dut, ASIC_DIV)
    ub._active_tasks.append(cocotb.start_soon(env.monitor_tx()))
    pins = Pins(dut)
    drive_soc_reset(dut, False)
    pins.t_release = get_sim_time("ns")
    return env, pins


async def expect_banner(env: ub.Env) -> None:
    banner = await env.wait_rx(len(ub.ul.BANNER), 400_000)
    assert banner == ub.ul.BANNER, f"banner {banner!r}"


async def first_uart_activity(dut) -> None:
    """Return when the bootloader starts the banner: the strap decision is then past."""
    await with_timeout(FallingEdge(dut.uart_tx_o), 800_000, "ns")


def crypto(dut):
    return dut.u_soc.u_crypto


def aes_core(dut):
    return dut.u_soc.u_crypto.g_aes.u_aes


# A program for the load window: print "Z" on the UART, then loop.
TINY = ub.struct.pack("<4I", 0x200022B7, 0x05A00313, 0x0062A023, 0x0000006F)


@cocotb.test()
async def test_normal_boot_is_unchanged(dut):
    env, pins = await boot(dut, 0)
    try:
        await expect_banner(env)
        resp = await env.cmd(ub.ul.CMD_INFO)
        assert resp.ok and resp.payload == ub.good_info_payload(), f"INFO {resp}"
        resp = await env.write(ub.SRAM_BASE, TINY)
        assert resp.ok, f"WRITE refused: {resp.error}"
        mark = len(env.rx)
        resp = await env.cmd(ub.ul.CMD_JUMP, ub.struct.pack("<I", ub.SRAM_BASE))
        assert resp.ok, f"JUMP refused: {resp.error}"
        await env.run_until(lambda: b"Z" in bytes(env.rx[mark:]), 100_000)
        assert pins.seq == [], f"gpio_out_o changed on a normal boot: {pins.seq}"
        assert int(dut.gpio_oe_o.value) == 0, "gpio_oe_o driven on a normal boot"
        assert int(crypto(dut).key_seen_q.value) == 0, "a normal boot wrote the AES key"
    finally:
        pins.kill()


@cocotb.test()
async def test_near_miss_strap_does_not_start(dut):
    """One wrong bit in the 12-bit strap, a shifted strap, and all ones give a normal boot."""
    for gpio_in in (STRAP ^ (1 << 20), STRAP ^ (1 << 31), 0xFFFF_FFFF, STRAP >> 1):
        env, pins = await boot(dut, gpio_in)
        try:
            await first_uart_activity(dut)
            dut._log.info(
                "no flash: %d clk_i cycles from reset release to the banner start bit",
                pins.cycles(get_sim_time("ns")),
            )
            await ClockCycles(dut.clk_i, 2_000)
            assert pins.seq == [], f"gpio_in 0x{gpio_in:08x} started the self-test"
            assert int(dut.gpio_oe_o.value) == 0
            assert int(crypto(dut).key_seen_q.value) == 0
        finally:
            pins.kill()


async def run_selftest(
    dut, gpio_in: int = STRAP, cpu_period_ns: int = ub.CLK_PERIOD_NS
) -> tuple[ub.Env, Pins]:
    env, pins = await boot(dut, gpio_in, cpu_period_ns)
    await env.run_until(lambda: pins.t_done != 0, 200_000)
    await ClockCycles(dut.clk_i, 200)
    return env, pins


@cocotb.test()
async def test_selftest_shows_every_ciphertext_word_and_passes(dut):
    # The low 20 bits of gpio_in_i are not part of the strap.
    env, pins = await run_selftest(dut, STRAP | 0xF_FFFF)
    try:
        got = [f"{v:05x}" for v in pins.seq]
        assert pins.seq == expected_pins(), f"pin sequence {got}"
        assert int(dut.gpio_oe_o.value) == PIN_OE
        assert int(crypto(dut).key_q.value) == 0, "key not wiped"
        assert int(aes_core(dut).rk_q.value) == 0, "round key not wiped"
        assert int(crypto(dut).key_seen_q.value) == 0xF, "key_valid is documented as staying 1"
        dut._log.info(
            "self-test: %d clk_i cycles from reset release to first pin change, %d to done",
            pins.cycles(pins.t_first),
            pins.cycles(pins.t_done),
        )
        await expect_banner(env)  # the bootloader runs after the test
        assert pins.seq == expected_pins(), "the bootloader changed the pins"
    finally:
        pins.kill()


@cocotb.test()
async def test_timeout_shows_no_data_and_wipes_the_key(dut):
    """STATUS.done stuck low: no DOUT word reaches the pins, done without pass, key wiped."""
    fault = cocotb.start_soon(stuck_bit(dut, crypto(dut).done_q, 0, 0))
    env, pins = await run_selftest(dut)
    try:
        assert pins.seq == [DONE], f"pin sequence {[f'{v:05x}' for v in pins.seq]}"
        assert int(crypto(dut).key_q.value) == 0, "key not wiped"
        await expect_banner(env)
    finally:
        fault.kill()
        pins.kill()


@cocotb.test()
async def test_selftest_sequence_at_other_clock_ratios(dut):
    """The CPU clock slower and faster than the fabric clock: the pins do not change."""
    for cpu_period_ns in (5, 1):
        env, pins = await run_selftest(dut, STRAP, cpu_period_ns)
        try:
            assert pins.seq == expected_pins(), f"cpu period {cpu_period_ns} ns: {pins.seq}"
        finally:
            pins.kill()


async def stuck_bit(dut, signal, bit: int, value: int) -> None:
    """Model a stuck-at fault on one flop: force the bit after every clock edge."""
    while True:
        await FallingEdge(dut.clk_i)
        v = int(signal.value)
        signal.value = (v | (1 << bit)) if value else (v & ~(1 << bit))


async def check_fault_is_seen(dut, signal, bit: int, value: int) -> None:
    fault = cocotb.start_soon(stuck_bit(dut, signal, bit, value))
    env, pins = await run_selftest(dut)
    try:
        good = expected_pins()
        assert len(pins.seq) >= 2 and pins.seq[-1] & DONE, "no done"
        assert pins.seq != good, f"stuck-at-{value} on bit {bit} of {signal._name} not seen"
        assert not pins.seq[-1] & PASS, f"stuck-at-{value} on bit {bit} of {signal._name} passed"
        # A data difference, not only the pass flag.
        data = [v & 0xFFFF for v in pins.seq[:-1]]
        assert data != [v & 0xFFFF for v in good[:-1]], "only the pass flag differs"
    finally:
        fault.kill()
        pins.kill()


@cocotb.test()
async def test_stuck_key_bit_is_seen(dut):
    await check_fault_is_seen(dut, crypto(dut).key_q, 0, 0)
    await check_fault_is_seen(dut, crypto(dut).key_q, 127, 1)


@cocotb.test()
async def test_stuck_round_key_bit_is_seen(dut):
    await check_fault_is_seen(dut, aes_core(dut).rk_q, 77, 0)
    await check_fault_is_seen(dut, aes_core(dut).rk_q, 5, 1)


@cocotb.test()
async def test_stuck_ciphertext_path_bit_is_seen(dut):
    await check_fault_is_seen(dut, aes_core(dut).s_q, 64, 1)
