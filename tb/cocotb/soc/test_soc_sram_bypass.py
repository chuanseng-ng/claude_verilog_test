"""Read-data bypass of the two SoC-fabric SRAMs (tb_soc_sram_bypass, SRAM_SKY130 arm).

The DUTs are sram_controller and npu_weight_mem. Their macro outputs have six consumers: the two
collar registers and the two skid-buffer words of sram_controller, and the capture register and the
collar register of npu_weight_mem. With scan_mode_i = 1 none of them may see a macro output. With
scan_mode_i = 0 all of them read the macro.

The test drives the macro outputs with a new value in each cycle, on top of a memory image, so a
value that is independent of the memory is also independent of the macro pins.

Doc: tm:ch:dft-architecture"""

import random
from typing import Any

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

ALL = 0xFFFF_FFFF
SRAM_BASE = 0x0000_2000
DEPTH = 1024
CYCLES = 1200
WINDOW = 16  # word addresses that the stimulus uses
Trace = list[list[tuple[str, int]]]

INPUTS = (
    "s_awid s_awaddr s_awlen s_awsize s_awburst s_awvalid s_wdata s_wstrb s_wlast s_wvalid "
    "s_bready s_arid s_araddr s_arlen s_arsize s_arburst s_arvalid s_rready wm_wr_en_i "
    "wm_wr_addr_i wm_wr_data_i wm_rd_en_i wm_rd_addr_i mb_en_i mb_ce_i mb_we_i mb_wmask_i "
    "mb_addr_i mb_din_i"
).split()
OUTPUTS = (
    "s_awready s_wready s_bid s_bresp s_bvalid s_arready s_rid s_rdata s_rresp s_rlast s_rvalid "
    "wm_rd_data_o mb_sram_dout0_o mb_sram_dout1_o mb_npu_dout0_o"
).split()
# The six flop groups that take macro read data.
CONSUMERS = ("sram.rd_q0", "sram.rd_q1", "sram.buf0", "sram.buf1", "wmem.rd_data", "wmem.rd_q")


def consumers(dut: Any) -> dict[str, Any]:
    """Handles of the flops that take macro read data."""
    return {
        "sram.rd_q0": dut.u_sram.u_mbist_rd0.rd_q,
        "sram.rd_q1": dut.u_sram.u_mbist_rd1.rd_q,
        "sram.buf0": dut.u_sram.buf_data_q[0],
        "sram.buf1": dut.u_sram.buf_data_q[1],
        "wmem.rd_data": dut.u_wmem.rd_data_o,
        "wmem.rd_q": dut.u_wmem.u_mbist_rd0.rd_q,
    }


def macros(dut: Any) -> list[Any]:
    """The two 4 KB macro models."""
    return [dut.u_sram.u_sram_macro, dut.u_wmem.u_sram_macro]


def state(dut: Any) -> list[tuple[str, int]]:
    """Every flop that can capture or forward SRAM read data, the observe flops and the outputs."""
    rec = [(n, int(h.value)) for n, h in consumers(dut).items()]
    rec += [
        ("sram.rd_pend_q", int(dut.u_sram.rd_pend_q.value)),
        ("sram.buf_v0", int(dut.u_sram.buf_v_q[0].value)),
        ("sram.buf_v1", int(dut.u_sram.buf_v_q[1].value)),
        ("sram.obs", int(dut.u_sram.u_sram_obs.obs_q.value)),
        ("wmem.obs", int(dut.u_wmem.u_sram_obs.obs_q.value)),
    ]
    return rec + [(p, int(getattr(dut, p).value)) for p in OUTPUTS]


def idle_inputs(dut: Any) -> None:
    """Idle inputs."""
    for name in INPUTS:
        getattr(dut, name).value = 0


def random_inputs(dut: Any, rng: random.Random) -> None:
    """Random AXI, weight-memory and MBIST bus stimulus."""

    def addr() -> int:
        return SRAM_BASE + 4 * rng.randrange(WINDOW)

    def flag(p: float) -> int:
        return int(rng.random() < p)

    values = {
        "s_awid": rng.getrandbits(4),
        "s_awaddr": addr(),
        "s_awlen": rng.randrange(4),
        "s_awsize": 2,
        "s_awburst": 1,
        "s_awvalid": flag(0.5),
        "s_wdata": rng.getrandbits(32),
        "s_wstrb": rng.getrandbits(4),
        "s_wlast": flag(0.4),
        "s_wvalid": flag(0.6),
        "s_bready": flag(0.7),
        "s_arid": rng.getrandbits(4),
        "s_araddr": addr(),
        "s_arlen": rng.randrange(4),
        "s_arsize": 2,
        "s_arburst": 1,
        "s_arvalid": flag(0.8),
        "s_rready": flag(0.5),
        "wm_wr_en_i": flag(0.2),
        "wm_wr_addr_i": rng.randrange(WINDOW),
        "wm_wr_data_i": rng.getrandbits(32),
        "wm_rd_en_i": flag(0.6),
        "wm_rd_addr_i": rng.randrange(WINDOW),
        "mb_en_i": flag(0.3),
        "mb_ce_i": flag(0.7),
        "mb_we_i": flag(0.3),
        "mb_wmask_i": rng.getrandbits(4),
        "mb_addr_i": rng.randrange(WINDOW),
        "mb_din_i": rng.getrandbits(32),
    }
    for name, value in values.items():
        getattr(dut, name).value = value


class Image:
    """Memory image and the macro-output values that go with it. pattern: "zero", "one" or a
    seed."""

    def __init__(self, pattern: str | int) -> None:
        self.fixed = {"zero": 0, "one": ALL}.get(str(pattern))
        self.rng = random.Random(f"image {pattern}")

    def word(self) -> int:
        """Word."""
        return self.rng.getrandbits(32) if self.fixed is None else self.fixed

    def fill(self, dut: Any) -> None:
        """Load both macros."""
        for m in macros(dut):
            for a in range(DEPTH):
                m.mem[a].value = self.word()

    def drive_dout(self, dut: Any) -> None:
        """Put new values on the four macro read ports."""
        for m in macros(dut):
            m.dout0.value = self.word()
            m.dout1.value = self.word()


def scan_load(dut: Any, rng: random.Random) -> dict[str, int]:
    """Put independent values in the consumers, as a scan load does. Without it the scan mode only
    alternates between a word and its inverse."""
    values = {n: rng.getrandbits(32) for n in CONSUMERS}
    for name, handle in consumers(dut).items():
        handle.value = values[name]
    return values


async def reset(dut: Any, scan: int) -> None:
    """Reset."""
    idle_inputs(dut)
    dut.scan_mode_i.value = scan
    dut.rst_n.value = 0
    for _ in range(4):
        await FallingEdge(dut.clk)
    await Timer(1, "ns")
    dut.rst_n.value = 1


async def drive(dut: Any, image: Image, rng: random.Random, cycles: int) -> Trace:
    """Drive. The macro outputs change just after the falling edge, as the macro launches them.
    About one cycle in eight starts with a scan load."""
    trace = []
    loads = random.Random(21)
    for _ in range(cycles):
        await FallingEdge(dut.clk)
        await Timer(1, "ns")
        trace.append(state(dut))
        random_inputs(dut, rng)
        image.drive_dout(dut)
        if loads.random() < 0.125:
            scan_load(dut, loads)
    return trace


async def run(dut: Any, pattern: str | int, scan: int) -> Trace:
    """One run from a scrubbed start: flops without a reset get the same value in each run."""
    scrub = Image("zero")
    scrub.fill(dut)
    await reset(dut, 1)
    await drive(dut, scrub, random.Random(1), 300)
    image = Image(pattern)
    image.fill(dut)
    await reset(dut, scan)
    return await drive(dut, image, random.Random(7), CYCLES)


def differing(a: Trace, b: Trace) -> dict[str, int]:
    """Return {name: first cycle} of every traced name that differs between two runs."""
    first: dict[str, int] = {}
    for cyc, (x, y) in enumerate(zip(a, b)):
        for (name, vx), (_, vy) in zip(x, y):
            if vx != vy:
                first.setdefault(name, cyc)
    return first


def start_clock(dut: Any) -> None:
    """Start clock."""
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())


@cocotb.test()
async def test_scan_mode_ignores_sram_contents(dut: Any) -> None:
    """scan_mode_i = 1: all-0, all-1 and two random images, with the macro outputs toggling, give
    the same flops and outputs."""
    start_clock(dut)
    ref = await run(dut, "zero", 1)
    for pattern in ("one", 11, 22):
        diff = differing(ref, await run(dut, pattern, 1))
        assert not diff, f"memory image {pattern} is visible in scan mode: {diff}"
    # Without this the comparison could pass because no consumer ever changes.
    stuck = {n for n in CONSUMERS if len({dict(rec)[n] for rec in ref}) <= 8}
    assert not stuck, f"stimulus does not load these consumers: {stuck}"


@cocotb.test()
async def test_functional_mode_reads_the_sram(dut: Any) -> None:
    """Negative control of the check above: with scan_mode_i = 0 two images must change every
    consumer."""
    start_clock(dut)
    diff = differing(await run(dut, 11, 0), await run(dut, 22, 0))
    blind = set(CONSUMERS) - set(diff)
    assert not blind, f"the macro contents do not reach these consumers: {blind}"


def skid_next(pre: dict[str, int], data: int) -> tuple[int, int]:
    """Next value of the two skid-buffer words, as sram_controller defines it."""
    v0, v1 = pre["buf_v0"], pre["buf_v1"]
    d0, d1 = pre["sram.buf0"], pre["sram.buf1"]
    if v0 and pre["s_rready"]:
        d0, v0 = d1, v1
    if pre["rd_pend"]:
        if v0:
            d1 = data
        else:
            d0 = data
    return d0, d1


def expected_next(pre: dict[str, int], scan: int) -> dict[str, int]:
    """Value of each consumer after the clock edge. In scan mode each macro output is replaced by
    the inverse of one read capture register."""
    if scan:
        port0 = ~pre["sram.rd_q0"] & ALL
        port1 = ~pre["sram.buf1"] & ALL
        weight = ~pre["wmem.rd_data"] & ALL
    else:
        port0, port1, weight = pre["sram_dout0"], pre["sram_dout1"], pre["wmem_dout0"]
    gate = ALL if pre["mb_en"] else 0
    buf0, buf1 = skid_next(pre, port1)
    return {
        "sram.rd_q0": port0 & gate,
        "sram.rd_q1": port1 & gate,
        "sram.buf0": buf0,
        "sram.buf1": buf1,
        "wmem.rd_data": weight,
        "wmem.rd_q": weight & gate,
    }


async def check_capture(dut: Any, scan: int) -> None:
    """Per cycle: load independent values into the consumers, as a scan load does, then compare
    every bit of every consumer after one clock edge."""
    image = Image(33)
    image.fill(dut)
    await reset(dut, scan)
    rng = random.Random(9)
    loads = {"port0": 0, "slot0": 0, "slot1": 0, "weight_gated": 0}
    for cyc in range(CYCLES):
        await FallingEdge(dut.clk)
        await Timer(1, "ns")
        random_inputs(dut, rng)
        image.drive_dout(dut)
        loaded = scan_load(dut, rng)
        await Timer(1, "ns")
        pre = {n: int(h.value) for n, h in consumers(dut).items()}
        assert pre == loaded, f"cycle {cyc}: the scan load did not take: {pre} != {loaded}"
        pre.update(
            rd_pend=int(dut.u_sram.rd_pend_q.value),
            buf_v0=int(dut.u_sram.buf_v_q[0].value),
            buf_v1=int(dut.u_sram.buf_v_q[1].value),
            s_rready=int(dut.s_rready.value),
            mb_en=int(dut.mb_en_i.value),
            sram_dout0=int(dut.u_sram.u_sram_macro.dout0.value),
            sram_dout1=int(dut.u_sram.u_sram_macro.dout1.value),
            wmem_dout0=int(dut.u_wmem.u_sram_macro.dout0.value),
        )
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        got = {n: int(h.value) for n, h in consumers(dut).items()}
        want = expected_next(pre, scan)
        wrong = {n: (hex(got[n]), hex(want[n])) for n in CONSUMERS if got[n] != want[n]}
        assert not wrong, f"cycle {cyc}, (got, want): {wrong}"
        free = not (pre["buf_v0"] and not (pre["buf_v1"] == 0 and pre["s_rready"]))
        loads["port0"] += pre["mb_en"]
        loads["slot0"] += pre["rd_pend"] and free
        loads["slot1"] += pre["rd_pend"] and not free
        loads["weight_gated"] += not pre["mb_en"]
    assert min(loads.values()) > 20, f"too few cycles of one kind: {loads}"


@cocotb.test()
async def test_scan_mode_capture_value(dut: Any) -> None:
    """scan_mode_i = 1: every consumer takes the inverse of its port's capture register."""
    start_clock(dut)
    await check_capture(dut, 1)


@cocotb.test()
async def test_functional_capture_value(dut: Any) -> None:
    """scan_mode_i = 0: every consumer takes the macro output."""
    start_clock(dut)
    await check_capture(dut, 0)


async def bist(dut: Any, we: int, addr: int, word: int) -> tuple[int, int, int]:
    """One MBIST access on the shared bus. Returns the three registered read ports."""
    for name, value in (
        ("mb_en_i", 1),
        ("mb_ce_i", 1),
        ("mb_we_i", we),
        ("mb_wmask_i", 0xF),
        ("mb_addr_i", addr),
        ("mb_din_i", word),
    ):
        getattr(dut, name).value = value
    for _ in range(4):
        await FallingEdge(dut.clk)
    await Timer(1, "ns")
    return (
        int(dut.mb_sram_dout0_o.value),
        int(dut.mb_sram_dout1_o.value),
        int(dut.mb_npu_dout0_o.value),
    )


@cocotb.test()
async def test_mbist_reads_the_real_sram_after_a_scan_test(dut: Any) -> None:
    """Scan mode on, then off: each MBIST read port returns the word in its macro, and a flipped bit
    shows."""
    start_clock(dut)
    scrub = Image(44)
    scrub.fill(dut)
    await reset(dut, 1)
    await drive(dut, scrub, random.Random(3), 400)
    await reset(dut, 0)
    for addr, word in ((5, 0xA5A5_0F0F), (DEPTH - 1, 0x0123_4567)):
        await bist(dut, 1, addr, word)
        assert await bist(dut, 0, addr, word) == (word, word, word)
    for k, m in enumerate(macros(dut)):
        m.mem[DEPTH - 1].value = 0x0123_4567 ^ (1 << (11 * k + 7))
    got = await bist(dut, 0, DEPTH - 1, 0)
    assert got == (0x0123_45E7, 0x0123_45E7, 0x0127_4567), f"flipped bits not seen: {got}"
