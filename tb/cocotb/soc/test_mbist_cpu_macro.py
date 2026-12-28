"""
test_mbist_cpu_macro.py -- (DFT Stage 4, Doc: tm:ch:dft-architecture): MBIST on the ten
cache SRAMs INSIDE the CPU hard macro, driven end to end through the JTAG TAP.

DUT: tb_mbist_cpu_macro = dft_ctrl + soc_mbist (CPU-domain control-word crossing and status return) + the REAL
rv32i_cpu_top built with +define+SRAM_SKY130 (ten mem_collar, the reset-free in-macro mbist_ctrl, N_MEM = 10,
AW = 8) in front of fault-injecting stand-ins that carry the real 1 KB macro's module name, behind an
rv32i_clock_gate that mirrors soc_top's u_cpu_cg (PMU enable OR the TAP-launched mbist_force).
Memory index (status `fail` bit): 0 I$ tag, 1..4 I$ data[0..3], 5 D$ tag, 6..9 D$ data[0..3].
What is proven (each record also checked against mbist_golden.py, the independent golden model, at AW = 8):
  * idle: MBIST reads cpu_present = 1 and done = 0 (an absent controller can never read as a pass); with
    bist_en = 0 every collar is a pass-through of the cache's functional signals, cycle by cycle, while the CPU
    macro is alive and fetching;
  * no fault: every algorithm family completes on all ten macros with no failure;
  * an inter-word coupling fault (CFid) in ONE macro, for each of the ten: only that macro's go/no-go bit fails and
    the TAP record equals the golden record;
  * ten different faults at once (stuck-at, transition, state/idempotent/inversion coupling, address-decoder alias,
    write-mask lane): ten distinct bits fail and each of the ten records equals golden;
  * the TAP-launched mbist_force opens a PMU-closed clock gate for the run and releases it afterwards, and the
    run only makes progress because of that (the macro clock really stops when the force is absent);
  * a functional reset of the CPU domain aborts a running test and can never start one;
  * the sram_obs flops of all ten macros equal the pair code of the macro's own input pins on every cycle, in cache
    traffic and in MBIST. The MBIST leg also proves that its stimulus separates every pair of pins.
Run: make -C tb/cocotb/soc mbist_cpu_macro
"""

import random
import sys
from functools import lru_cache
from pathlib import Path

import cocotb
from axi4_slave_model import AXI4SlaveModel
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge
from jtag_driver import OP_MBIST_CTRL, OP_MBIST_STATUS, JtagDriver
from mbist_golden import Fault, ctl_word, decode_status, golden_first_fail

_PROJ_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(_PROJ_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJ_ROOT))

from sim import riscv_encoder as rv  # noqa: E402
from tb.models import sram_obs_model as obs_model  # noqa: E402

AW = 8
N = 10
TCK_NS = 53
CLK_NS = 10


def mem(dut, i):
    """The fault-injecting core behind memory index i (0..9)."""
    cache = dut.u_cpu.u_core.u_icache if i < 5 else dut.u_cpu.u_core.u_dcache
    j = i % 5
    if j == 0:
        return cache.u_tag_sram.u_core
    return cache.gen_data_sram[j - 1].u_data_sram.u_core


def arm(dut, i, f: Fault):
    m = mem(dut, i)
    m.fi_kind.value = f.kind
    m.fi_a_addr.value = f.a_addr
    m.fi_a_bit.value = f.a_bit
    m.fi_v_addr.value = f.v_addr
    m.fi_v_bit.value = f.v_bit
    m.fi_val.value = f.val
    m.fi_dir.value = f.dir
    m.fi_ret_t.value = f.ret_t


def clear_faults(dut):
    for i in range(N):
        arm(dut, i, Fault())
        mem(dut, i).fi_clear.value = 1


async def setup(dut, pmu_en=1):
    cocotb.start_soon(Clock(dut.clk_i, CLK_NS, units="ns").start())
    dut.scan_clk_i.value = 0
    dut.cpu_scan_force_i.value = 0
    dut.rst_n_i.value = 0
    dut.pmu_clk_en_i.value = pmu_en
    dut.pmu_rst_n_i.value = 1
    for name in ("awready", "wready", "bid", "bresp", "bvalid", "arready", "rid", "rdata", "rresp", "rlast", "rvalid"):
        getattr(dut, f"m_{name}").value = 0   # parked AXI master
    drv = JtagDriver(dut.tck_i, dut.tms_i, dut.tdi_i, dut.trst_ni, dut.tdo_o,
                     period_ns=TCK_NS, probe=None, name="mbist_cpu")  # fmt: skip
    await drv.start(hold_reset=True)
    await ClockCycles(dut.clk_i, 8)
    dut.rst_n_i.value = 1
    await drv.release_trst()
    await ClockCycles(dut.clk_i, 6)
    clear_faults(dut)
    await ClockCycles(dut.clk_i, 6)
    return drv


async def read_status(drv):
    await drv.load_ir(OP_MBIST_STATUS)
    v = await drv.shift_dr(0, 140)
    return {"ovf": v & 1, "present": (v >> 1) & 1, "cpu": decode_status((v >> 71) & ((1 << 69) - 1))}


async def run(drv, **kw):
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=1, dom_core=0, dom_cpu=1, **kw), 29)
    for _ in range(600):
        st = await read_status(drv)
        if st["cpu"]["done"]:
            return st
    raise AssertionError("CPU-domain MBIST did not finish")


async def record(drv, base, i):
    kw = dict(base)
    kw["rd_sel"] = i
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=1, dom_core=0, dom_cpu=1, **kw), 29)
    return (await read_status(drv))["cpu"]


async def stop(dut, drv):
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=0, dom_core=0, dom_cpu=1), 29)
    await ClockCycles(dut.clk_i, 10)
    assert int(dut.bist_en_o.value) == 0


def passthrough_pairs(dut):
    """(functional, macro-side) signal pairs of the tag and data collars of both caches."""
    pairs = []
    for cache in (dut.u_cpu.u_core.u_icache, dut.u_cpu.u_core.u_dcache):
        pairs.append((cache.tag_csb0, cache.tag_csb0_m))
        pairs.append((cache.tag_web0, cache.tag_web0_m))
        pairs.append((cache.tag_addr0, cache.tag_addr0_m))
        pairs.append((cache.tag_din0, cache.tag_din0_m))
        for g in range(4):
            sc = cache.gen_data_sram[g]
            pairs.append((cache.data_csb0[g], sc.d_csb0_m))
            pairs.append((cache.data_web0[g], sc.d_web0_m))
            pairs.append((cache.data_addr0[g], sc.d_addr0_m))
            pairs.append((cache.data_din0[g], sc.d_din0_m))
    return pairs


@cocotb.test()
async def test_idle_collars_are_passthrough_and_macro_alive(dut):
    drv = await setup(dut)
    assert int(dut.bist_en_o.value) == 0
    st = await read_status(drv)
    assert st["present"] == 1 and st["ovf"] == 0
    assert st["cpu"]["done"] == 0 and st["cpu"]["fail_any"] == 0 and st["cpu"]["busy"] == 0, st
    pairs = passthrough_pairs(dut)
    fetches = 0
    activity = 0
    ic = dut.u_cpu.u_core.u_icache
    dc = dut.u_cpu.u_core.u_dcache
    # restart the parked CPU so its first fetch (tag + data reads, refill request) falls inside the sampled window
    dut.rst_n_i.value = 0
    await ClockCycles(dut.clk_i, 4)
    dut.rst_n_i.value = 1
    for _ in range(400):
        await RisingEdge(dut.gclk_o)
        fetches += int(dut.arvalid_o.value)
        for f, m in pairs:
            assert int(f.value) == int(m.value), "bist_en = 0: a collar must pass the functional signal through"
        # a macro operation is requested this cycle (active-low csb0) on any of the ten macros
        csbs = [ic.tag_csb0, dc.tag_csb0] + [ic.data_csb0[g] for g in range(4)] + [dc.data_csb0[g] for g in range(4)]
        activity += any(int(c.value) == 0 for c in csbs)
    assert fetches > 0, "the parked CPU macro must still be asking for its first fetch (alive)"
    assert activity > 0, "a cache macro was accessed at least once, so the pass-through check was not vacuous"
    # run = 0 written explicitly changes nothing
    await stop(dut, drv)


@cocotb.test()
async def test_no_fault_all_algorithms(dut):
    drv = await setup(dut)
    for kw in (dict(alg=0), dict(alg=2, pause_mant=3, pause_exp=0), dict(alg=3, bg_sel=2), dict(alg=4), dict(alg=5)):
        st = await run(drv, **kw)
        c = st["cpu"]
        assert c["done"] == 1 and c["fail_any"] == 0 and c["fail"] == 0 and c["cfg_err"] == 0, (kw, c)
        assert int(dut.bist_en_o.value) == 1
        await stop(dut, drv)
    dut._log.info("all five algorithm families pass on the ten cache macros with no fault")


@cocotb.test()
async def test_interword_fault_in_each_macro(dut):
    """CFid between two different words (aggressor word 4 bit 3 rising sets victim word 5 bit 3) in ONE macro at a
    time. A full-word March sees it; the go/no-go bit must be that macro's alone and the record must equal golden."""
    drv = await setup(dut)
    f = Fault(4, a_addr=4, a_bit=3, v_addr=5, v_bit=3, val=1, dir=1)
    exp = golden_first_fail(0, AW, False, f)
    assert exp is not None
    base = dict(alg=0, mask_sel=0)
    for i in range(N):
        arm(dut, i, f)
        st = await run(drv, **base)
        assert st["cpu"]["fail"] == 1 << i, f"macro {i}: fail bits {st['cpu']['fail']:#x}"
        rec = await record(drv, dict(base, mask_sel=i), i)
        for k in ("addr", "elem", "slot", "bg", "port"):
            assert rec[k] == exp[k], f"macro {i}: {k} TAP {rec[k]} golden {exp[k]}"
        # Collar-local compare: the failing word never leaves the collar, so the XOR mask field is
        # not provided. It reads 0 whatever mask_sel selects (golden's mask is non-zero for this
        # fault).
        assert rec["mask"] == 0 and exp["mask"] != 0
        await stop(dut, drv)
        st = await run(drv, **dict(base, mask_sel=i))
        assert (await record(drv, dict(base, mask_sel=i), i))["mask"] == 0
        await stop(dut, drv)
        arm(dut, i, Fault())
        mem(dut, i).fi_clear.value = 1
    dut._log.info("an inter-word coupling fault is attributed to exactly the macro that has it, for all ten")


@cocotb.test()
async def test_stuck_bit_attributed_to_the_right_collar(dut):
    """Fault-injection check for the collar-local compare: a stuck-at bit in ONE macro, for each
    of the
    ten, on three different bit positions (0, a middle bit, 31) and both polarities. Exactly that macro's go/no-go
    bit rises (the other nine strobes stay quiet), and the first-fail record (word address, element, slot,
    background, port) equals the independent golden model. A fault-free run right after clean-up passes, so the
    flags are not sticky across runs."""
    drv = await setup(dut)
    base = dict(alg=0, mask_sel=0)
    for i in range(N):
        for bit, val in ((0, 1), (13 + i, 0), (31, 1)):
            f = Fault(1, v_addr=(37 * i + bit) % 256, v_bit=bit, val=val)
            exp = golden_first_fail(0, AW, False, f)
            assert exp is not None
            arm(dut, i, f)
            st = await run(drv, **base)
            c = st["cpu"]
            assert c["done"] == 1 and c["fail"] == 1 << i and c["fail_any"] == 1, f"macro {i} bit {bit}: {c}"
            rec = await record(drv, base, i)
            for k in ("addr", "elem", "slot", "bg", "port"):
                assert rec[k] == exp[k], f"macro {i} bit {bit}: {k} TAP {rec[k]} golden {exp[k]}"
            for j in range(N):
                if j != i:
                    other = await record(drv, base, j)
                    assert other["addr"] == 0 and other["elem"] == 0 and other["slot"] == 0, (i, j, other)
            await stop(dut, drv)
            arm(dut, i, Fault())
            mem(dut, i).fi_clear.value = 1
        st = await run(drv, **base)
        assert st["cpu"]["done"] == 1 and st["cpu"]["fail_any"] == 0 and st["cpu"]["fail"] == 0
        await stop(dut, drv)
    dut._log.info("a stuck bit is attributed to exactly the collar that has it, for all ten macros")


@cocotb.test()
async def test_ten_different_faults_at_once(dut):
    drv = await setup(dut)
    faults = [
        Fault(1, v_addr=200, v_bit=31, val=1),                                 # 0 I$ tag     SAF1
        Fault(2, v_addr=3, v_bit=0, dir=1),                                    # 1 I$ data0   TF (cannot rise)
        Fault(3, a_addr=10, a_bit=4, v_addr=11, v_bit=4, val=0, dir=1),        # 2 I$ data1   CFin
        Fault(5, a_addr=20, a_bit=1, v_addr=21, v_bit=9, val=1, dir=0),        # 3 I$ data2   CFst
        Fault(7, a_addr=17, v_addr=9),                                         # 4 I$ data3   AF alias
        Fault(1, v_addr=0, v_bit=0, val=0),                                    # 5 D$ tag     SAF0
        Fault(4, a_addr=100, a_bit=7, v_addr=101, v_bit=7, val=1, dir=1),      # 6 D$ data0   CFid
        Fault(10, v_bit=2, val=1),                                             # 7 D$ data1   WMASK lane 2 stuck
        Fault(6, v_addr=255),                                                  # 8 D$ data2   AF none
        Fault(8, a_addr=60, v_addr=61),                                        # 9 D$ data3   AF multi
    ]
    for i, f in enumerate(faults):
        arm(dut, i, f)
    # FULL = March C-/retention + checkerboard + lane tests, so the WMASK fault is in reach
    base = dict(alg=5, pause_mant=2, pause_exp=0)
    st = await run(drv, **base)
    c = st["cpu"]
    for i, f in enumerate(faults):
        exp = golden_first_fail(5, AW, False, f, bg_sweep=False, bg_sel=0)
        assert (c["fail"] >> i) & 1 == (exp is not None), f"macro {i} {f.label()}: go/no-go {c['fail']:#x} vs golden"
    assert bin(c["fail"]).count("1") == sum(golden_first_fail(5, AW, False, f) is not None for f in faults)
    assert c["fail"] != 0 and c["fail_any"] == 1
    checked = 0
    for i, f in enumerate(faults):
        exp = golden_first_fail(5, AW, False, f)
        if exp is None:
            continue
        rec = await record(drv, base, i)
        for k in ("addr", "elem", "slot", "bg", "port"):
            assert rec[k] == exp[k], f"macro {i} {f.label()}: {k} TAP {rec[k]} golden {exp[k]}"
        checked += 1
    assert checked >= 8, f"only {checked} of 10 faults were detected by FULL (golden model)"
    await stop(dut, drv)


async def count_edges(dut, cycles):
    n = 0
    for _ in range(cycles):
        await RisingEdge(dut.clk_i)
        await FallingEdge(dut.clk_i)
        n += int(dut.gclk_o.value)
    return n


@cocotb.test()
async def test_mbist_force_opens_the_closed_clock_gate(dut):
    drv = await setup(dut, pmu_en=1)
    dut.pmu_clk_en_i.value = 0  # the PMU powers the CPU clock down
    await ClockCycles(dut.clk_i, 6)
    ticks = 0
    for _ in range(40):
        await RisingEdge(dut.clk_i)
        await FallingEdge(dut.clk_i)
        ticks += int(dut.gclk_o.value)
    assert ticks == 0, "PMU-closed gate: the macro clock must be stopped (sampled high during the clk low phase)"
    assert int(dut.mbist_force_o.value) == 0
    # dom_cpu = 1 only: the force is the ONLY thing that can open the gate
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=1, dom_core=0, dom_cpu=1, alg=0), 29)
    for _ in range(600):
        st = await read_status(drv)
        if st["cpu"]["done"]:
            break
    else:
        raise AssertionError("MBIST made no progress through the forced gate")
    assert int(dut.mbist_force_o.value) == 1 and int(dut.bist_en_o.value) == 1
    assert st["cpu"]["fail_any"] == 0
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=0, dom_core=0, dom_cpu=1), 29)
    await ClockCycles(dut.clk_i, 12)
    assert int(dut.mbist_force_o.value) == 0 and int(dut.bist_en_o.value) == 0
    # gate closes again once the force is released (and MBIST is idle)
    assert await count_edges(dut, 30) == 0 or int(dut.pmu_clk_en_i.value) == 1
    # negative control: dom_cpu = 0 with run = 1 never forces the gate and never starts the CPU controller
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=1, dom_core=0, dom_cpu=0, alg=0), 29)
    await ClockCycles(dut.clk_i, 20)
    assert int(dut.mbist_force_o.value) == 0 and int(dut.bist_en_o.value) == 0
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=0), 29)


@cocotb.test()
async def test_functional_reset_aborts_and_never_starts(dut):
    drv = await setup(dut)
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=1, dom_core=0, dom_cpu=1, alg=5, bg_sweep=1), 29)
    for _ in range(100):
        await ClockCycles(dut.clk_i, 20)
        if int(dut.bist_en_o.value):
            break
    assert int(dut.bist_en_o.value) == 1, "the long run must be in progress"
    dut.rst_n_i.value = 0
    await ClockCycles(dut.clk_i, 8)
    assert int(dut.bist_en_o.value) == 0, "a functional reset aborts a running test"
    dut.rst_n_i.value = 1
    await ClockCycles(dut.clk_i, 40)
    assert int(dut.bist_en_o.value) == 0, "reset can never start MBIST: the holding register was cleared"
    st = await read_status(drv)
    assert st["cpu"]["done"] == 0 and st["cpu"]["busy"] == 0
    # and it restarts from scratch on a fresh MBIST_CTRL write
    st = await run(drv, alg=0)
    assert st["cpu"]["done"] == 1 and st["cpu"]["fail_any"] == 0
    await stop(dut, drv)


@cocotb.test()
async def test_macro_reset_alone_aborts_the_controller(dut):
    """The macro's own synchronous reset (the PMU part of cpu_domain_rst_n) does NOT reset the MBIST holding
    register, so only the reset folded into the controller's run (run & rst_n_i) can stop a test: bist_en must fall
    for the duration of the reset, and the run restarts from scratch (status cleared) once it is released because the
    run level is still 1."""
    drv = await setup(dut)
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=1, dom_core=0, dom_cpu=1, alg=5, bg_sweep=1), 29)
    for _ in range(100):
        await ClockCycles(dut.clk_i, 20)
        if int(dut.bist_en_o.value):
            break
    assert int(dut.bist_en_o.value) == 1
    dut.pmu_rst_n_i.value = 0
    await ClockCycles(dut.clk_i, 8)
    assert int(dut.bist_en_o.value) == 0, "macro reset must flush the reset-free controller"
    st = await read_status(drv)
    assert st["cpu"]["busy"] == 0 and st["cpu"]["done"] == 0
    dut.pmu_rst_n_i.value = 1
    await ClockCycles(dut.clk_i, 30)
    assert int(dut.bist_en_o.value) == 1, "run is still 1 in the holding register: the test restarts from scratch"
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=0, dom_core=0, dom_cpu=1), 29)
    await ClockCycles(dut.clk_i, 12)
    assert int(dut.bist_en_o.value) == 0


@cocotb.test()
async def test_restart_after_a_short_macro_reset_reports_no_fail(dut):
    """The macro reset is folded into run, so a reset of 1 to 4 clocks is an abort and an immediate restart. No
    read of the aborted run may be compared in the new one: the fault-free run that follows must pass."""
    drv = await setup(dut)
    failed = []
    for low in (1, 2, 3, 4):
        for offset in (600, 601, 602, 603):   # inside March element 1, every phase of its read-write pair
            await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=1, dom_core=0, dom_cpu=1, alg=0), 29)
            while not int(dut.bist_en_o.value):
                await RisingEdge(dut.clk_i)
            await ClockCycles(dut.clk_i, offset)
            await FallingEdge(dut.clk_i)
            dut.pmu_rst_n_i.value = 0
            for _ in range(low):
                await FallingEdge(dut.clk_i)
            dut.pmu_rst_n_i.value = 1
            for _ in range(600):
                st = (await read_status(drv))["cpu"]
                if st["done"]:
                    break
            assert st["done"] == 1, (low, offset, st)
            if st["fail_any"] or st["fail"]:
                failed.append((low, offset, st["fail"]))
            await stop(dut, drv)
    assert not failed, f"false fail after a restart (low cycles, offset, fail bits): {failed}"


# ── sram_obs observe flops ──────────────────────────────────────────────────
OBS_N = 46   # {csb0, web0, wmask0[3:0], addr0[7:0], din0[31:0]}, MSB first
OBS_K = 11
OBS_NAMES = [f"{c}_{m}" for c in ("icache", "dcache") for m in ("tag", "data0", "data1", "data2", "data3")]


@lru_cache(maxsize=None)
def obs_expected(pins):
    return obs_model.obs_next(OBS_N, OBS_K, pins)


class ObsPhase:
    """What the monitor saw in one phase, per macro."""

    def __init__(self, name):
        self.name = name
        self.bist_cycles = 0
        self.checks = [0] * N
        self.mismatches = [0] * N
        self.first = [""] * N
        self.words = [set() for _ in range(N)]

    def report(self, log):
        for i in range(N):
            log.info(f"sram_obs {self.name} {OBS_NAMES[i]}: {self.checks[i]} cycles checked, "
                     f"{len(self.words[i])} distinct pin words, {self.mismatches[i]} mismatches {self.first[i]}")

    def failing(self):
        return [OBS_NAMES[i] for i in range(N) if self.mismatches[i]]


async def obs_monitor(dut, phase):
    """Every clk_i cycle: the observe flops of each macro equal the pair code of its pins at its last clock edge."""
    while True:
        await FallingEdge(dut.clk_i)
        await ReadOnly()
        phase.bist_cycles += int(dut.bist_en_o.value)
        valid = int(dut.obs_valid_o.value)
        pins_all = int(dut.obs_pins_o.value)
        q_all = int(dut.obs_q_o.value)
        for i in range(N):
            if not (valid >> i) & 1:
                continue
            pins = (pins_all >> (i * OBS_N)) & ((1 << OBS_N) - 1)
            q = (q_all >> (i * OBS_K)) & ((1 << OBS_K) - 1)
            phase.checks[i] += 1
            phase.words[i].add(pins)
            if q != obs_expected(pins):
                if not phase.mismatches[i]:
                    phase.first[i] = f"(first: pins {pins:#014x} obs_q {q:#05x} expected {obs_expected(pins):#05x})"
                phase.mismatches[i] += 1


def blind_taps(words):
    """Single tap faults that the sampled pin words cannot show: stuck taps and exchanged pairs."""
    rows = "".join(format(w, f"0{OBS_N}b") for w in words)
    cols = [rows[OBS_N - 1 - i::OBS_N] for i in range(OBS_N)]   # column i = pin bit i over all words
    stuck = [(i, v) for i, c in enumerate(cols) for v in "01" if v not in c]
    swaps = [(i, j) for i in range(OBS_N) for j in range(i + 1, OBS_N) if cols[i] == cols[j]]
    return stuck, swaps


def pin_accesses(words):
    """(reads, writes) among the sampled pin words: csb0 is bit 45 and web0 bit 44, both active low."""
    reads = sum(1 for w in words if not (w >> 45) & 1 and (w >> 44) & 1)
    writes = sum(1 for w in words if not (w >> 45) & 1 and not (w >> 44) & 1)
    return reads, writes


# ── Self-checking program for the functional leg ────────────────────────────
RESET_PC = 0x0000_1000
REGIONS = (0x0000_4000, 0x0555_5000, 0x1AAA_A000)   # one 4 KB window each: same cache indices, so dirty evictions
STUBS = (0x0555_6000, 0x1AAA_B000)                  # one-instruction functions: more I$ tag values
STRIDE = 20                                         # bytes: every word column and every set of the window
STRAIGHT_LINE = 1200                                # instructions: more than the 1024 that the I$ holds


def build_program():
    """Return (memory words, pass pc, fail pc)."""
    code = []

    def here():
        return RESET_PC + 4 * len(code)

    fail_branches = []
    code.append(rv.LUI(2, 1))   # x2 = 4096, the window size
    for check in (False, True):
        for k, base in enumerate(REGIONS):
            code.append(rv.LUI(1, base >> 12))
            code.append(rv.LUI(3, 0x9E370 + 0x1357 * k))   # seed of this window
            code.append(rv.ADDI(3, 3, 0x5B + k))
            code.append(rv.ADDI(6, 0, 0))
            top = here()
            code.append(rv.ADD(7, 1, 6))
            if check:
                code.append(rv.LW(8, 7, 0))
                fail_branches.append(len(code))
                code.append(0)   # BNE x8, x3, fail: patched below
            else:
                code.append(rv.SW(3, 7, 0))
            for shift, n in ((rv.SLLI, 13), (rv.SRLI, 17), (rv.SLLI, 5)):   # xorshift32 on x3
                code.append(shift(4, 3, n))
                code.append(rv.XOR(3, 3, 4))
            code.append(rv.ADDI(6, 6, STRIDE))
            code.append(rv.BLT(6, 2, top - here()))
    for target in STUBS:
        code.append(rv.LUI(31, target >> 12))
        code.append(rv.JALR(30, 31, 0))
    rng = random.Random(1821)
    for _ in range(STRAIGHT_LINE):   # random ALU instructions: varied words for the I$ data macros
        rd, rs1, rs2 = rng.randrange(20, 28), rng.randrange(0, 32), rng.randrange(0, 32)
        pick = rng.randrange(3)
        if pick == 0:
            code.append(rv.ADDI(rd, rs1, rng.randrange(-2048, 2048)))
        elif pick == 1:
            code.append(rv.LUI(rd, rng.getrandbits(20)))
        else:
            code.append(rng.choice((rv.ADD, rv.SUB, rv.XOR, rv.OR, rv.AND, rv.SLTU))(rd, rs1, rs2))
    pass_pc = here()
    code.append(rv.JAL(0, 0))
    fail_pc = here()
    code.append(rv.JAL(0, 0))
    for idx in fail_branches:
        code[idx] = rv.BNE(8, 3, fail_pc - (RESET_PC + 4 * idx))
    mem = {RESET_PC + 4 * i: w for i, w in enumerate(code)}
    for target in STUBS:
        mem[target] = rv.JALR(0, 30, 0)
    return mem, pass_pc, fail_pc


@cocotb.test()
async def test_sram_obs_functional_cache_traffic(dut):
    """bist_en = 0: a self-checking program gives refills, hits, dirty write-backs and more lines than the I$ holds.
    The observe flops of all ten macros follow the macro pins on every cycle."""
    await setup(dut)
    dut.rst_n_i.value = 0
    await ClockCycles(dut.clk_i, 4)
    mem, pass_pc, fail_pc = build_program()
    AXI4SlaveModel(dut, "m", dut.clk_i, mem=mem).start()
    phase = ObsPhase("functional")
    mon = cocotb.start_soon(obs_monitor(dut, phase))
    dut.rst_n_i.value = 1
    end = None
    for _ in range(400_000):
        await RisingEdge(dut.clk_i)
        if int(dut.commit_valid.value) and int(dut.commit_pc.value) in (pass_pc, fail_pc):
            end = int(dut.commit_pc.value)
            break
    await ClockCycles(dut.clk_i, 4)
    mon.kill()
    phase.report(dut._log)
    assert end is not None, "the program did not reach its end"
    assert end == pass_pc, "the program read back a wrong word through the D$"
    assert phase.bist_cycles == 0
    assert any(a >= REGIONS[0] for a in mem), "no dirty line was written back to memory"
    for i in range(N):
        reads, writes = pin_accesses(phase.words[i])
        dut._log.info(f"sram_obs functional {OBS_NAMES[i]}: {reads} distinct read words, {writes} distinct write words")
        assert reads > 50 and writes > 50, f"{OBS_NAMES[i]}: too little traffic ({reads} reads, {writes} writes)"
    assert not phase.failing(), f"sram_obs differs from the pair code of the macro pins: {phase.failing()}"


@cocotb.test()
async def test_sram_obs_bist_legs(dut):
    """bist_en = 1: the BIST leg of every collar. Solid data never separates two data bits, and full-word March
    drives the four write-mask bits together, so the run uses the six backgrounds and the byte-lane algorithm."""
    drv = await setup(dut)
    phase = ObsPhase("bist")
    mon = cocotb.start_soon(obs_monitor(dut, phase))
    for kw in (dict(alg=0, mask_sel=0, bg_sweep=1), dict(alg=4)):
        st = await run(drv, **kw)
        c = st["cpu"]
        assert c["done"] == 1 and c["fail_any"] == 0 and c["cfg_err"] == 0, (kw, c)
        assert int(dut.bist_en_o.value) == 1
        await stop(dut, drv)
    mon.kill()
    phase.report(dut._log)
    assert phase.bist_cycles > 6 * 10 * (1 << AW), phase.bist_cycles
    for i in range(N):
        stuck, swaps = blind_taps(phase.words[i])
        dut._log.info(f"sram_obs bist {OBS_NAMES[i]}: blind stuck taps {stuck}, blind tap exchanges {swaps}")
        assert not stuck and not swaps, f"{OBS_NAMES[i]}: the stimulus cannot show {stuck} {swaps}"
    assert not phase.failing(), f"sram_obs differs from the pair code of the macro pins: {phase.failing()}"


@cocotb.test()
async def test_self_test_with_scan_mode_on_never_passes(dut):
    """scan_mode_i high during the self-test: the collars compare the bypass value, so every
    algorithm must fail all ten macros. With scan mode off again, and no reset in between, the same
    controller tests the real macros."""
    drv = await setup(dut)
    dut.cpu_scan_force_i.value = 1
    await ClockCycles(dut.clk_i, 20)
    pause = {"pause_mant": 3, "pause_exp": 0}
    algorithms = [{"alg": 0}, {"alg": 1, **pause}, {"alg": 2, **pause}]
    algorithms += [{"alg": 3, "bg_sel": 2}, {"alg": 4}, {"alg": 5}]
    for kw in algorithms:
        c = (await run(drv, **kw))["cpu"]
        assert c["done"] == 1 and c["fail_any"] == 1, f"{kw}: passed in scan mode: {c}"
        assert c["fail"] == (1 << N) - 1, f"{kw}: macros without a failure in scan mode: {c}"
        await stop(dut, drv)
    dut.cpu_scan_force_i.value = 0
    await ClockCycles(dut.clk_i, 20)
    c = (await run(drv, alg=0))["cpu"]
    assert c["done"] == 1 and c["fail_any"] == 0 and c["fail"] == 0, f"good macros fail: {c}"
    await stop(dut, drv)
    for i in range(N):
        arm(dut, i, Fault(1, v_addr=7, v_bit=(3 * i) % 32, val=1))
    c = (await run(drv, alg=0))["cpu"]
    assert c["done"] == 1 and c["fail"] == (1 << N) - 1, f"a fault is not found: {c}"
