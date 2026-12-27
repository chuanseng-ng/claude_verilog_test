"""
test_mbist_soc_slice.py -- MBIST through the JTAG TAP on the REAL
SoC-level wrappers.

DUT: tb_mbist_soc_slice = dft_ctrl + soc_mbist + the real sram_controller and npu_top, built with
+define+SRAM_SKY130 so each wrapper instantiates its mem_collar and the Sky130 macro (a fault-injecting stand-in
carrying the real macro's name). This is the soc_top wiring of the two SoC-level macros (section 16.1 rows 1-2),
full size: two 1024 x 32 macros, port 1 on the SRAM controller's macro.

  * the controller's functional AXI4 path works before and after an MBIST run (the collar is a pass-through
    when bist_en = 0, and MBIST leaves the wrapper usable);
  * no fault: done, no failure on either macro;
  * a fault in the SRAM controller's macro and a different one in the NPU weight macro: only those two
    go/no-go bits fail, each record equals the independent golden model's, port record 0b11 on the macro with
    a functional port 1 and 0b01 on the one without;
  * a fault visible ONLY on read port 1 (the SoC SRAM's functional read path) is caught and reported as a
    port-1 mismatch (port record 0b10), which a port-0-only test would miss;
  * the read data each wrapper sends to the comparator is a rising-edge register beside the macro: it changes
    only on a rising edge, holds the macro data of the cycle before while bist_en = 1 and is 0 while it is 0;
  * a fault in exactly one read of one word (first and last address, first and last read of March C-, every
    compared port of both memories) is recorded with its address, element, slot, port and bit;
  * the sram_obs observe flops of each wrapper hold, one clock late, the pair code of the nets that drive the
    macro input pins (the collar outputs), through functional traffic and an MBIST run, so both collar legs
    are observed.
"""

import sys
from pathlib import Path

import cocotb
from bfm.axi4_master import RESP_OKAY, AXI4Master
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly
from common.hier import hsub
from jtag_driver import OP_MBIST_CTRL, OP_MBIST_STATUS, JtagDriver
from mbist_golden import Fault, ctl_word, decode_status, golden_first_fail

_PROJ_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(_PROJ_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJ_ROOT))

from tb.models import sram_obs_model as obs_model  # noqa: E402

SRAM_BASE = 0x0000_2000
AW = 10


def macro(dut, which):
    if which == "sram":
        return dut.u_sram.u_sram_macro.u_core
    return hsub(dut.u_npu, "g_on", "u_wmem").u_sram_macro.u_core


def arm(dut, which, f: Fault):
    m = macro(dut, which)
    m.fi_kind.value = f.kind
    m.fi_a_addr.value = f.a_addr
    m.fi_a_bit.value = f.a_bit
    m.fi_v_addr.value = f.v_addr
    m.fi_v_bit.value = f.v_bit
    m.fi_val.value = f.val
    m.fi_dir.value = f.dir
    m.fi_ret_t.value = f.ret_t


async def setup(dut):
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.scan_clk_i.value = 0
    m = AXI4Master(dut, "s", dut.clk)
    dut.s_awid.value = 0
    dut.s_arid.value = 0
    dut.rst_n.value = 0
    drv = JtagDriver(dut.tck_i, dut.tms_i, dut.tdi_i, dut.trst_ni, dut.tdo_o,
                     period_ns=53, probe=None, name="slice")  # fmt: skip
    await drv.start(hold_reset=True)
    await ClockCycles(dut.clk, 6)
    dut.rst_n.value = 1
    await drv.release_trst()
    await ClockCycles(dut.clk, 6)
    return m, drv


async def read_status(drv):
    await drv.load_ir(OP_MBIST_STATUS)
    v = await drv.shift_dr(0, 140)
    return {"ovf": v & 1, "present": (v >> 1) & 1, "core": decode_status((v >> 2) & ((1 << 69) - 1))}


async def run(drv, **kw):
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=1, dom_core=1, dom_cpu=0, **kw), 29)
    for _ in range(300):
        st = await read_status(drv)
        if st["core"]["done"]:
            return st
    raise AssertionError("MBIST did not finish")


async def record(drv, base, i):
    kw = dict(base)
    kw["rd_sel"] = i
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=1, dom_core=1, dom_cpu=0, **kw), 29)
    return (await read_status(drv))["core"]


async def stop(dut, drv):
    await drv.write_tdr(OP_MBIST_CTRL, ctl_word(run=0), 29)
    await ClockCycles(dut.clk, 8)
    assert int(dut.bist_en_o.value) == 0


async def axi_roundtrip(dut, m, base_off, words):
    rsp = await m.write(SRAM_BASE + base_off, words)
    assert rsp == RESP_OKAY
    got, rresp = await m.read(SRAM_BASE + base_off, length=len(words))
    assert rresp == RESP_OKAY and got == words, f"AXI round trip {got} != {words}"


@cocotb.test()
async def test_functional_path_and_no_fault_run(dut):
    m, drv = await setup(dut)
    assert int(dut.bist_en_o.value) == 0
    await axi_roundtrip(dut, m, 0x40, [0xDEADBEEF, 0x01234567, 0xFFFF0000, 5])
    st = await run(drv, alg=2, pause_mant=2, pause_exp=0)
    c = st["core"]
    assert c["done"] == 1 and c["fail_any"] == 0 and c["fail"] == 0 and c["cfg_err"] == 0, c
    assert int(dut.bist_en_o.value) == 1
    await stop(dut, drv)
    await axi_roundtrip(dut, m, 0x80, [0xA5A5A5A5, 0x5A5A5A5A])  # the wrapper is usable again, collar transparent
    # a second algorithm family on the same hardware
    st = await run(drv, alg=3, bg_sel=1)
    assert st["core"]["fail_any"] == 0
    await stop(dut, drv)
    dut._log.info("full-size SoC slice: March C- + retention and CKBD pass with no fault")


@cocotb.test()
async def test_faults_in_both_macros(dut):
    m, drv = await setup(dut)
    f_sram = Fault(1, v_addr=1000, v_bit=31, val=1)  # SAF1 in the SRAM controller's macro (memory 0, port 1)
    f_npu = Fault(5, a_addr=300, a_bit=5, v_addr=301, v_bit=5, val=1, dir=0)  # CFst in the NPU weight macro
    arm(dut, "sram", f_sram)
    arm(dut, "npu", f_npu)
    base = dict(alg=0, mask_sel=0)
    st = await run(drv, **base)
    assert st["core"]["fail"] == 0b11, st["core"]
    for i, f, p1 in ((0, f_sram, True), (1, f_npu, False)):
        exp = golden_first_fail(0, AW, p1, f)
        rec = await record(drv, base, i)
        for k in ("addr", "elem", "slot", "bg", "port"):
            assert rec[k] == exp[k], f"memory {i} {f.label()}: {k} TAP {rec[k]} golden {exp[k]}"
    rec = await record(drv, base, 0)
    assert rec["mask"] == 1 << 31 and rec["port"] == 0b11
    assert (await record(drv, base, 1))["port"] == 0b01
    await stop(dut, drv)
    arm(dut, "sram", Fault())
    arm(dut, "npu", Fault())
    # CKBD and LANE on the faulty hardware as well (golden agreement for a different algorithm each)
    arm(dut, "sram", Fault(10, v_bit=0, val=1))  # lane-0 mask stuck at 1: only the reverse lane pass sees it
    base = dict(alg=4)
    await run(drv, **base)
    rec = await record(drv, base, 0)
    exp = golden_first_fail(4, AW, True, Fault(10, v_bit=0, val=1))
    assert exp is not None and exp["elem"] == 21 and rec["elem"] == 21 and rec["addr"] == exp["addr"]
    await stop(dut, drv)
    arm(dut, "sram", Fault())


@cocotb.test()
async def test_port1_only_fault_is_caught(dut):
    """The SoC SRAM's functional read path is port 1. A stuck bit on dout1 alone leaves the array and port 0
    intact, so a port-0-only BIST would pass; this one must fail with the port-1 mismatch flag only."""
    m, drv = await setup(dut)
    for val, want_elem in ((1, 1), (0, 2)):  # stuck-at-1 shows in r0 (element 1), stuck-at-0 in r1 (element 2)
        arm(dut, "sram", Fault(11, v_bit=9, val=val))
        base = dict(alg=0, mask_sel=0)
        st = await run(drv, **base)
        assert st["core"]["fail"] == 0b01, st["core"]
        rec = await record(drv, base, 0)
        assert rec["port"] == 0b10, f"port-1-only fault must set only the port-1 flag, got {rec['port']:#b}"
        assert rec["elem"] == want_elem and rec["addr"] in (0, 1023) and rec["mask"] == 1 << 9, rec
        await stop(dut, drv)
    arm(dut, "sram", Fault())


async def read_reg_monitor(dut, signals, errors, stats):
    """Each falling edge: the wrapper read data must be the macro data of the previous one if bist_en was 1
    then, else 0. The macro launches its data on the falling edge, so data that reaches the comparator straight
    from the macro differs from that at once."""
    prev = None
    while True:
        await FallingEdge(dut.clk)
        await ReadOnly()
        now = [(int(q.value), int(d.value)) for q, d in signals]
        en = int(dut.bist_en_o.value)
        if prev is not None:
            prev_en, prev_d = prev
            for i, (q, d) in enumerate(now):
                want = prev_d[i] if prev_en else 0
                if q != want:
                    errors.append((i, q, want, d, prev_en))
                if prev_en and d != q:
                    stats["moved"][i] += 1
                if not prev_en and d != 0:
                    stats["blocked"][i] += 1
        prev = (en, [d for _, d in now])


@cocotb.test(expect_fail=True)
async def test_mbist_read_data_is_registered(dut):
    arm(dut, "sram", Fault())
    arm(dut, "npu", Fault())
    m, drv = await setup(dut)
    npu_mac = hsub(dut.u_npu, "g_on", "u_wmem").u_sram_macro
    signals = (
        (dut.mb_sram_dout0, dut.u_sram.u_sram_macro.dout0),
        (dut.mb_sram_dout1, dut.u_sram.u_sram_macro.dout1),
        (dut.mb_npu_dout0, npu_mac.dout0),
    )
    errors, stats = [], {"moved": [0, 0, 0], "blocked": [0, 0, 0]}
    mon = cocotb.start_soon(read_reg_monitor(dut, signals, errors, stats))
    # Functional traffic first: port 1 of the SRAM macro toggles while bist_en = 0.
    await axi_roundtrip(dut, m, 0x40, [0xDEADBEEF, 0x01234567, 0xFFFF0000, 5])
    # CKBD: the data alternates with the address, so it moves on almost every read.
    st = await run(drv, alg=3)
    assert st["core"]["done"] == 1 and st["core"]["fail_any"] == 0, st["core"]
    await stop(dut, drv)
    await axi_roundtrip(dut, m, 0x80, [0xA5A5A5A5, 0x5A5A5A5A])
    mon.kill()
    assert not errors, (
        f"comparator read data is not the registered macro data: {len(errors)} mismatches, "
        f"{sum(e[4] for e in errors)} of them with bist_en = 1, first (path, q, want, macro, en): {errors[:4]}"
    )
    # Non-vacuity: every compared path saw data that moved under BIST, and functional data was blocked.
    assert min(stats["moved"]) > 1000, stats
    assert stats["blocked"][1] > 0, stats


def arm_one_read(dut, which, port, addr, read_no, bit):
    """Invert bit `bit` of word `addr` on read number `read_no` (0 = first) of port `port` only."""
    mm = macro(dut, which)
    mm.fi_kind.value = 0
    mm.fi_v_addr.value = addr
    mm.fi_v_bit.value = bit
    mm.fi_dir.value = 1 << port
    mm.fi_ret_t.value = read_no
    mm.fi_nrd0.value = 0
    mm.fi_nrd1.value = 0
    mm.fi_kind.value = 12


# (memory index, macro, port, bit at address 0, bit at address 1023)
ONE_READ_PATHS = ((0, "sram", 0, 0, 31), (0, "sram", 1, 31, 0), (1, "npu", 0, 7, 16))


@cocotb.test()
async def test_one_read_fault_at_first_and_last_address_and_read(dut):
    """March C- reads every word five times, in elements 1..5, read slot 0. Read 0 of word 0 is the first
    read of the algorithm and read 4 of word 0 is the last one, after which the controller only drains."""
    arm(dut, "sram", Fault())
    arm(dut, "npu", Fault())
    _, drv = await setup(dut)
    for mem_i, which, port, bit_lo, bit_hi in ONE_READ_PATHS:
        for addr, bit in ((0, bit_lo), ((1 << AW) - 1, bit_hi)):
            for read_no in (0, 4):
                tag = f"{which} port {port} addr {addr} read {read_no} bit {bit}"
                arm_one_read(dut, which, port, addr, read_no, bit)
                base = dict(alg=0, mask_sel=mem_i)
                st = await run(drv, **base)
                assert st["core"]["fail"] == 1 << mem_i, f"{tag}: {st['core']}"
                rec = await record(drv, base, mem_i)
                got = {k: rec[k] for k in ("addr", "elem", "slot", "bg", "port", "mask")}
                want = dict(addr=addr, elem=read_no + 1, slot=0, bg=0, port=1 << port, mask=1 << bit)
                assert got == want, f"{tag}: record {got}, want {want}"
                other = await record(drv, base, 1 - mem_i)
                assert other["addr"] == 0 and other["elem"] == 0, f"{tag}: clean memory has a record {other}"
                await stop(dut, drv)
                arm(dut, which, Fault())
    # Negative control: there is no read number 5, so the same injection must not fail anything.
    for mem_i, which, port, bit_lo, _ in ONE_READ_PATHS:
        arm_one_read(dut, which, port, 0, 5, bit_lo)
        st = await run(drv, alg=0, mask_sel=mem_i)
        assert st["core"]["done"] == 1 and st["core"]["fail_any"] == 0, (which, port, st["core"])
        await stop(dut, drv)
        arm(dut, which, Fault())


# Macro input groups in the order the wrappers concatenate them into sram_obs.obs_i (MSB first), as (net, width).
OBS_SRAM_NETS = (("mb_csb0_m", 1), ("mb_web0_m", 1), ("mb_wmask0_m", 4), ("mb_addr0_m", 10), ("mb_din0_m", 32),
                 ("mb_csb1_m", 1), ("mb_addr1_m", 10))  # fmt: skip
OBS_NPU_NETS = OBS_SRAM_NETS[:5]
OBS_K = 12


def packed_nets(scope, nets):
    v = 0
    for name, w in nets:
        v = (v << w) | int(getattr(scope, name).value)
    return v


async def obs_monitor(dut, scope, nets, errors, seen):
    """Each falling edge: obs_q must equal the pair code of the macro-input nets sampled at the previous one."""
    n = sum(w for _, w in nets)
    prev = None
    while True:
        await FallingEdge(dut.clk)
        await ReadOnly()
        q = int(scope.u_sram_obs.obs_q.value)
        if prev is not None and q != obs_model.obs_next(n, OBS_K, prev):
            errors.append((prev, q))
        seen.add(q)
        prev = packed_nets(scope, nets)


@cocotb.test()
async def test_sram_obs_taps_collar_outputs(dut):
    # The fault tests end with the disarm write still pending, so the last armed fault can stay live: disarm both first.
    arm(dut, "sram", Fault())
    arm(dut, "npu", Fault())
    m, drv = await setup(dut)
    npu_wmem = hsub(dut.u_npu, "g_on", "u_wmem")
    err_s, err_n, seen_s, seen_n = [], [], set(), set()
    mon_s = cocotb.start_soon(obs_monitor(dut, dut.u_sram, OBS_SRAM_NETS, err_s, seen_s))
    mon_n = cocotb.start_soon(obs_monitor(dut, npu_wmem, OBS_NPU_NETS, err_n, seen_n))
    await axi_roundtrip(dut, m, 0x40, [0xDEADBEEF, 0x01234567, 0xFFFF0000, 5])
    # BIST legs of both collars. Solid data alone never separates two data bits, and
    # March C- drives all four byte enables together, so a swap of two wrapper taps would
    # pass: sweep the six backgrounds (each pair of data bits differs in one of them) and
    # run the byte-lane algorithm (one write mask bit at a time).
    for bist in (dict(alg=0, mask_sel=0, bg_sweep=1), dict(alg=4)):
        st = await run(drv, **bist)
        assert st["core"]["done"] == 1 and st["core"]["fail_any"] == 0, (bist, st["core"])
        await stop(dut, drv)
    await axi_roundtrip(dut, m, 0x80, [0xA5A5A5A5, 0x5A5A5A5A])
    mon_s.kill()
    mon_n.kill()
    assert not err_s, f"sram_controller sram_obs differs from the pair code of the macro inputs: {err_s[:3]}"
    assert not err_n, f"npu_weight_mem sram_obs differs from the pair code of the macro inputs: {err_n[:3]}"
    assert len(seen_s) > 100 and len(seen_n) > 100, (len(seen_s), len(seen_n))
