"""The same two memories in their behavioural arm (tb_soc_sram_bypass without SRAM_SKY130).

That arm has no macro and no bypass. scan_mode_i must have no effect on it.

Doc: tm:ch:dft-architecture"""

import random
from typing import Any

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from sram_backdoor import SRAM_ARRAY_PATHS_WRAPPER_TOP, sram_mem
from test_soc_sram_bypass import DEPTH, OUTPUTS, WINDOW, Trace, differing, random_inputs, reset

CYCLES = 1200
PAYLOAD_VALID = {"s_rdata": "s_rvalid", "s_rid": "s_rvalid", "s_bid": "s_bvalid"}


def clear(dut: Any) -> None:
    """Zero the memory words that the stimulus can reach, so that two runs start equal."""
    sram = sram_mem(dut, SRAM_ARRAY_PATHS_WRAPPER_TOP)
    for a in range(DEPTH):
        sram[a].value = 0
    for a in range(WINDOW):
        dut.u_wmem.gen_bank[0].u_sram_macro.mem[a].value = 0


def state(dut: Any) -> list[tuple[str, int]]:
    """Outputs. A response payload counts only while its valid is high, because its registers have
    no reset."""
    rec = []
    for port in OUTPUTS:
        valid = PAYLOAD_VALID.get(port)
        hidden = valid is not None and not int(getattr(dut, valid).value)
        rec.append((port, 0 if hidden else int(getattr(dut, port).value)))
    return rec


async def run(dut: Any, seed: int, scan: int | None) -> Trace:
    """One run. scan None toggles scan_mode_i at random."""
    await reset(dut, 0)
    clear(dut)
    # Flush the data registers, which have no reset.
    dut.wm_rd_en_i.value = 1
    for _ in range(4):
        await FallingEdge(dut.clk)
    await Timer(1, "ns")
    rng, modes, trace = random.Random(seed), random.Random(99), []
    for _ in range(CYCLES):
        await FallingEdge(dut.clk)
        await Timer(1, "ns")
        trace.append(state(dut))
        random_inputs(dut, rng)
        dut.scan_mode_i.value = modes.getrandbits(1) if scan is None else scan
    return trace


@cocotb.test()
async def test_scan_mode_has_no_effect(dut: Any) -> None:
    """The same stimulus with scan_mode_i 0, 1 and random gives the same outputs."""
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    ref = await run(dut, 7, 0)
    assert len({dict(rec)["s_rdata"] for rec in ref}) > 16, "no AXI read data was compared"
    assert len({dict(rec)["wm_rd_data_o"] for rec in ref}) > 8, "no weight read data was compared"
    for scan in (1, None):
        diff = differing(ref, await run(dut, 7, scan))
        assert not diff, f"scan_mode_i {scan} changes the behavioural arm: {diff}"


@cocotb.test()
async def test_behavioural_trace_is_not_blind(dut: Any) -> None:
    """Negative control of the check above: other write data must change both read paths."""
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    diff = differing(await run(dut, 7, 0), await run(dut, 8, 0))
    assert {"s_rdata", "wm_rd_data_o"} <= set(diff), f"the outputs do not follow the data: {diff}"
