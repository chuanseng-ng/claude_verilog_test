"""SRAM read-data bypass of the two L1 caches (tb_sram_bypass, SRAM_SKY130 arm).

With scan_mode_i = 1 no flop and no output may depend on an SRAM output; with scan_mode_i = 0 the
caches and the memory self-test read the real macros. Each run drives the same random stimulus, so
two runs that differ only in the memory contents must give the same trace with the scan mode on, and
different traces with it off.

Doc: tm:ch:dft-architecture"""

import random
from collections.abc import Callable
from typing import Any

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

CACHES = ("ic", "dc")
WORDS = 4
TAG_BITS = 20
TAG_MASK = (1 << TAG_BITS) - 1
ALL = 0xFFFF_FFFF
CS_SRAM_LATCH = 8
CYCLES = 1500
Trace = list[list[tuple[str, int]]]


def cache(dut: Any, name: str) -> Any:
    """Cache."""
    return getattr(dut, f"u_{name}")


def bank(c: Any, i: int) -> Any:
    """Bank."""
    return c.gen_data_sram[i]


def macros(c: Any) -> list[Any]:
    """Macros."""
    return [c.u_tag_sram] + [bank(c, i).u_data_sram for i in range(WORDS)]


def collars(c: Any) -> list[Any]:
    """Collars."""
    return [c.u_tag_collar] + [bank(c, i).u_data_collar for i in range(WORDS)]


def observers(c: Any) -> list[Any]:
    """Observers."""
    return [c.u_tag_obs] + [bank(c, i).u_data_obs for i in range(WORDS)]


def ports(dut: Any) -> list[tuple[str, Any]]:
    """Every testbench port that belongs to one of the caches, as (name, handle)."""
    return sorted((h._name, h) for h in dut if h._name.startswith(("ic_", "dc_")))


def inputs(dut: Any) -> list[tuple[str, Any]]:
    """Input ports of the two caches, taken from the two RTL port naming rules."""
    return [(n, h) for n, h in ports(dut) if n.split("_", 1)[1].endswith("_i")]


def state(dut: Any) -> list[tuple[str, int]]:
    """Everything that can capture or forward SRAM read data: caches' flops, collar flops,
    observe flops, outputs."""
    rec = []
    for n in CACHES:
        c = cache(dut, n)
        rec += [
            (f"{n}.state_q", int(c.state_q.value)),
            (f"{n}.tag_dout_r", int(c.tag_dout_r.value)),
        ]
        rec += [(f"{n}.data_dout_r{i}", int(c.data_dout_r[i].value)) for i in range(WORDS)]
        for k, col in enumerate(collars(c)):
            rec += [
                (f"{n}.rd{k}", int(col.g_cmp.u_mbist_rd0.rd_q.value)),
                (f"{n}.fail{k}", int(col.g_cmp.fail0_q.value)),
            ]
        rec += [(f"{n}.obs{k}", int(o.obs_q.value)) for k, o in enumerate(observers(c))]
    rec += [(p, int(h.value)) for p, h in ports(dut) if p.split("_", 1)[1].endswith("_o")]
    return rec


def idle_inputs(dut: Any) -> None:
    """Idle inputs."""
    for _, h in inputs(dut):
        h.value = 0


def random_inputs(dut: Any, rng: random.Random) -> None:
    """Random inputs."""
    for name, h in inputs(dut):
        sig = name.split("_", 1)[1]
        for prefix in ("ic_", "dc_", "axi_"):
            sig = sig.removeprefix(prefix)
        width = len(h)
        if sig == "addr_i":
            h.value = (rng.randrange(4) << 12) | (rng.randrange(4) << 4) | (rng.randrange(4) << 2)
        elif sig == "valid_i":
            h.value = int(rng.random() < 0.9)
        elif sig in ("arready_i", "awready_i", "wready_i", "rvalid_i", "bvalid_i", "rlast_i"):
            h.value = int(rng.random() < 0.6)
        elif sig in ("flush_i", "inval_i"):
            h.value = 0  # a flush walks all 256 lines and would hide the lookups
        elif sig == "invalidate_i":
            h.value = int(rng.random() < 0.001)
        elif sig == "mbist_en_i":
            h.value = int(rng.random() < 0.15)
        elif sig == "mbist_x_bg_i":
            h.value = rng.randrange(6)
        elif sig in ("rresp_i", "bresp_i"):
            h.value = 0
        else:
            h.value = rng.getrandbits(width)


def fill(dut: Any, pattern: str | int) -> None:
    """Load all ten macros. pattern is "zero", "one" or a seed."""
    rng = random.Random(pattern)
    for n in CACHES:
        for m in macros(cache(dut, n)):
            m.dout0.value = 0
            for a in range(256):
                word = rng.getrandbits(32)
                m.mem[a].value = {"zero": 0, "one": ALL}.get(str(pattern), word)


async def reset(dut: Any, scan: int) -> None:
    """Reset."""
    idle_inputs(dut)
    dut.test_en_i.value = scan
    dut.scan_mode_i.value = scan
    dut.rst_n.value = 0
    for _ in range(4):
        await FallingEdge(dut.clk)
    await Timer(1, "ns")
    dut.rst_n.value = 1


async def drive(dut: Any, rng: random.Random, cycles: int) -> Trace:
    """Drive."""
    trace = []
    for _ in range(cycles):
        await FallingEdge(dut.clk)
        await Timer(1, "ns")
        trace.append(state(dut))
        random_inputs(dut, rng)
    return trace


async def run(dut: Any, pattern: str | int, scan: int, seed: int = 7) -> Trace:
    """One run from a scrubbed start: flops without a reset are brought to the same value first."""
    fill(dut, "zero")
    await reset(dut, 1)
    await drive(dut, random.Random(1), 300)
    fill(dut, pattern)
    await reset(dut, scan)
    return await drive(dut, random.Random(seed), CYCLES)


def first_difference(a: Trace, b: Trace) -> tuple[int, list[tuple[str, int, int]]] | None:
    """First difference."""
    for cyc, (x, y) in enumerate(zip(a, b)):
        diff = [(nx, vx, vy) for (nx, vx), (_, vy) in zip(x, y) if vx != vy]
        if diff:
            return cyc, diff
    return None


def latches(trace: Trace) -> int:
    """Latches."""
    return sum(1 for rec in trace for n, v in rec if n.endswith(".state_q") and v == CS_SRAM_LATCH)


def start_clock(dut: Any) -> None:
    """Start clock."""
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())


@cocotb.test()
async def test_scan_mode_ignores_sram_contents(dut: Any) -> None:
    """scan_mode_i = 1: all-0, all-1 and two random memory images give the same flops and
    outputs."""
    start_clock(dut)
    ref = await run(dut, "zero", 1)
    assert latches(ref) > 50, "stimulus does not reach the SRAM latch state often enough"
    for pattern in ("one", 11, 22):
        diff = first_difference(ref, await run(dut, pattern, 1))
        assert diff is None, (
            f"memory image {pattern} changed the state, first at cycle {diff[0]}: {diff[1][:6]}"
        )


@cocotb.test()
async def test_functional_mode_reads_the_sram(dut: Any) -> None:
    """Negative control of the check above: with scan_mode_i = 0 the same two images must give
    different traces."""
    start_clock(dut)
    ref = await run(dut, 11, 0)
    diff = first_difference(ref, await run(dut, 22, 0))
    assert diff is not None, (
        "the memory contents have no effect with scan_mode_i = 0: the check is blind"
    )


def scan_load(dut: Any, rng: random.Random) -> None:
    """Put independent values in the capture registers, as a scan load does. Without it all banks
    stay equal."""
    for n in CACHES:
        c = cache(dut, n)
        c.tag_dout_r.value = rng.getrandbits(32)
        for i in range(WORDS):
            c.data_dout_r[i].value = rng.getrandbits(32)


async def step_and_capture(dut: Any, rng: random.Random) -> tuple[dict, dict]:
    """One cycle: state before the rising edge, SRAM outputs before it, flops after it."""
    await FallingEdge(dut.clk)
    await Timer(1, "ns")
    random_inputs(dut, rng)
    scan_load(dut, rng)
    await Timer(1, "ns")
    pre = {}
    for n in CACHES:
        c = cache(dut, n)
        pre[n] = (
            int(c.state_q.value),
            [int(c.tag_dout_r.value)] + [int(c.data_dout_r[i].value) for i in range(WORDS)],
            [int(m.dout0.value) for m in macros(c)],
        )
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    post = {
        n: [int(cache(dut, n).tag_dout_r.value)]
        + [int(cache(dut, n).data_dout_r[i].value) for i in range(WORDS)]
        for n in CACHES
    }
    return pre, post


async def check_capture(
    dut: Any, scan: int, expected: Callable[[list[int], list[int]], list[int]]
) -> None:
    """Check capture."""
    fill(dut, 33)
    await reset(dut, scan)
    rng = random.Random(9)
    seen = {n: 0 for n in CACHES}
    hist: dict[tuple[str, int], int] = {}
    for cyc in range(CYCLES):
        pre, post = await step_and_capture(dut, rng)
        for n in CACHES:
            st, regs, dout = pre[n]
            want = expected(regs, dout) if st == CS_SRAM_LATCH else regs
            seen[n] += st == CS_SRAM_LATCH
            hist[(n, st)] = hist.get((n, st), 0) + 1
            assert post[n] == want, f"{n} cycle {cyc} state {st}: got {post[n]}, want {want}"
    assert min(seen.values()) > 25, f"too few SRAM latch cycles: {seen} {sorted(hist.items())}"


@cocotb.test()
async def test_scan_mode_capture_value(dut: Any) -> None:
    """scan_mode_i = 1: a capture register loads the inverse of its own value; tag bits above the
    tag width come from data bank 0."""
    start_clock(dut)

    def expected(regs: list[int], _dout: list[int]) -> list[int]:
        """Expected."""
        tag = ~((regs[0] & TAG_MASK) | (regs[1] & ~TAG_MASK)) & ALL
        return [tag] + [~v & ALL for v in regs[1:]]

    await check_capture(dut, 1, expected)


@cocotb.test()
async def test_functional_capture_value(dut: Any) -> None:
    """scan_mode_i = 0: the capture registers load the macro outputs."""
    start_clock(dut)
    await check_capture(dut, 0, lambda _regs, dout: dout)


async def bist(
    dut: Any, we: int, addr: int, word: int, expect_read: bool = False
) -> dict[str, int]:
    """Broadcast one MBIST access to all ten macros and hold it for four cycles."""
    for n in CACHES:
        for sig, val in (
            ("en", 1),
            ("ce", 1),
            ("we", we),
            ("wmask", 0xF),
            ("addr", addr),
            ("din", word),
            ("x_rd", 0),
            ("x_bg", 0),
            ("x_xm", 0),
        ):
            getattr(dut, f"{n}_mbist_{sig}_i").value = val
    for _ in range(2):
        await FallingEdge(dut.clk)
    await Timer(1, "ns")
    for n in CACHES:
        getattr(dut, f"{n}_mbist_x_rd_i").value = int(expect_read)
    for _ in range(2):
        await FallingEdge(dut.clk)
    await Timer(1, "ns")
    return {n: int(getattr(dut, f"{n}_mbist_fail_o").value) for n in CACHES}


@cocotb.test()
async def test_mbist_tests_the_real_sram_after_a_scan_test(dut: Any) -> None:
    """Scan mode on, then off: the self-test passes on good macros and finds one flipped bit in
    each macro."""
    start_clock(dut)
    fill(dut, 44)
    await reset(dut, 1)
    await drive(dut, random.Random(3), 400)
    await reset(dut, 0)
    await bist(dut, 1, 5, 0)
    assert await bist(dut, 0, 5, 0, True) == {"ic": 0, "dc": 0}
    for n in CACHES:
        for k, macro in enumerate(macros(cache(dut, n))):
            macro.mem[5].value = 1 << (3 * k + 7)
            got = await bist(dut, 0, 5, 0, True)
            other = "dc" if n == "ic" else "ic"
            assert got == {n: 1 << k, other: 0}, f"{n} macro {k}: fail strobes {got}"
            macro.mem[5].value = 0


@cocotb.test()
async def test_scan_mode_compare_is_content_independent(dut: Any) -> None:
    """With the scan mode on, the collar compare sees the bypass value and not the macro."""
    start_clock(dut)
    got = []
    for pattern in ("zero", "one"):
        fill(dut, pattern)
        await reset(dut, 1)
        got.append(await bist(dut, 0, 5, 0, True))
    assert got[0] == got[1], f"collar compare depends on the memory contents: {got}"


async def drive_axi_legal(dut: Any, rng: random.Random, cycles: int) -> Trace:
    """drive() with legal mission stimulus: no self-test, and RLAST on beat ARLEN + 1. The caches
    trust the slave, so an early RLAST marks a partly filled line valid, and such a line shows what
    the macro held before."""
    trace = []
    beats = {n: 0 for n in CACHES}
    for _ in range(cycles):
        await FallingEdge(dut.clk)
        await Timer(1, "ns")
        trace.append(state(dut))
        random_inputs(dut, rng)
        for n in CACHES:
            getattr(
                dut, f"{n}_mbist_en_i"
            ).value = 0  # MBIST is destructive and never runs beside traffic
            last = beats[n] == int(getattr(dut, f"{n}_axi_arlen_o").value)
            getattr(dut, f"{n}_axi_rlast_i").value = int(last)
        await Timer(1, "ns")
        for n in CACHES:

            def sig(name: str, prefix: str = n) -> int:
                return int(getattr(dut, f"{prefix}_axi_{name}").value)

            if sig("arvalid_o") and sig("arready_i"):
                beats[n] = 0
            elif sig("rvalid_i") and sig("rready_o"):
                beats[n] += 1
    return trace


# Payload output -> the output that qualifies it (read data is valid while there is no stall).
PAYLOAD_VALID = {
    "rdata_o": "stall_o",
    "axi_araddr_o": "axi_arvalid_o",
    "axi_arlen_o": "axi_arvalid_o",
    "axi_arsize_o": "axi_arvalid_o",
    "axi_arburst_o": "axi_arvalid_o",
    "axi_awaddr_o": "axi_awvalid_o",
    "axi_awlen_o": "axi_awvalid_o",
    "axi_awsize_o": "axi_awvalid_o",
    "axi_awburst_o": "axi_awvalid_o",
    "axi_wdata_o": "axi_wvalid_o",
    "axi_wstrb_o": "axi_wvalid_o",
    "axi_wlast_o": "axi_wvalid_o",
}


def functional(trace: Trace) -> Trace:
    """The port values that a user of the caches reads: each payload only while it is valid."""
    out = []
    for rec in trace:
        values = dict(rec)
        row = []
        for name, value in rec:
            if not name.startswith(CACHES) or "." in name:
                continue
            cache_name, port = name.split("_", 1)
            port = port.removeprefix(f"{cache_name}_")
            if port in PAYLOAD_VALID:
                valid_port = PAYLOAD_VALID[port]
                if port == "rdata_o":
                    if values[f"{cache_name}_{cache_name}_{valid_port}"]:
                        continue
                elif not values[f"{cache_name}_{valid_port}"]:
                    continue
            row.append((name, value))
        out.append(row)
    return out


def match_tags(dut: Any) -> None:
    """Tags that the stimulus addresses can hit, the same for every data image. Without them a valid
    bit that survives the reset meets a random tag, hits almost never and stays unnoticed."""
    rng = random.Random(17)
    for n in CACHES:
        tag_macro = macros(cache(dut, n))[0]
        for a in range(256):
            tag_macro.mem[a].value = rng.randrange(4)


@cocotb.test()
async def test_reset_after_a_scan_test_hides_what_the_scan_left(dut: Any) -> None:
    """A scan test leaves unknown data in the macros. After scan mode off and a reset, the caches
    must behave the same for every memory image: no line may hit before its refill."""
    start_clock(dut)
    got = []
    for pattern in (101, 202):
        fill(dut, pattern)
        await reset(dut, 1)
        await drive_axi_legal(dut, random.Random(5), 600)
        fill(dut, pattern)
        match_tags(dut)
        await reset(dut, 0)
        got.append(functional(await drive_axi_legal(dut, random.Random(7), CYCLES)))
    assert any(v for row in got[0] for n, v in row if n.endswith("rdata_o")), (
        "no read data was compared"
    )
    diff = first_difference(got[0], got[1])
    assert diff is None, (
        f"state left by a scan test is visible after reset, cycle {diff[0]}: {diff[1][:6]}"
    )
