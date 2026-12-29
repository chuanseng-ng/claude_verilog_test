"""
test_soc_dft_scan.py -- DFT Stage 1a, SoC level. DUT: tb_soc_pll -> soc_top (PLL_IMPL=STUB),
exercised through its test-access ports. What is observable at a port is checked there. Internal
nets are read through the hierarchy (--public-flat-rw is on in this Makefile).
PROVES that the test controls reach the right places: both PLL reference roots run on scan_clk_i in
scan mode (functional clocks stopped), the derived resets in pll_subsystem follow the scan reset and
ignore the functional pins, the CPU clock gate opens in scan mode while its functional enable is
closed, gpu_domain_rst_n follows the scan reset, and scan_out is a defined 0.
DOES NOT prove that EVERY async reset and clock in the netlist is controllable. That all-nets
property is checked structurally by tools/dft/check_scan_clk_rst.py on the synthesised netlist, see
Doc: tm:ch:dft-architecture:14-stage-1a-implementation-record-bead-j41m2-scan-ready-fabric-rtl
Functional-mode bit-identity comes from the existing suites, which tie these ports inactive
(soc_clocks.drive_dft_inactive()).
Tests: functional baseline; scan mode on scan_clk_i alone; functional clocks ignored; scan reset
overrides functional (async); internal resets equal scan_rst_ni; cpu_gated_clk toggles with the
functional enable 0; scan_out is 0 until Stage 2; exit restores functional reset; CPU macro scan
boundary (bit-exact scan_in[7:6] map, control nets, pin leg), also under TAP serial scan with the
PINS at 0; the crypto key wipe on scan entry and exit, through soc_top.
The *_with_pmu_*_off tests power the domain down through the PMU by CPU firmware first (the CPU case
through DMA to PMU CTRL), then enter scan mode with scan_rst_ni at 1 so the PMU keeps its state.
Nothing is deposited on a net. CPU_OFF cases: the domain reset follows scan_rst_ni; dft_test_en
opens u_cpu_cg with every enable 0; the CPU clamp and its ack stay up (scan does not override the
PMU); scan exit leaves the CPU in reset with a constant gated clock and a later PMU wake works.
Not proven: a clamp acting on a live raw CPU output (the CPU is in reset), wake from retained state.
Run: make -C tb/cocotb/soc soc_dft_scan
Doc: tm:suite:soc-test-soc-dft-scan
"""

import sys
from pathlib import Path

import cocotb
from common.hier import hsub
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Edge, ReadOnly, RisingEdge, Timer
from jtag_driver import JtagDriver
from soc_clocks import drive_dft_inactive, start_soc_clocks

_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sim.riscv_encoder import ADDI, JAL, LUI, SW  # noqa: E402

PERIOD_NS = 10
LOCK_CYCLES = 16  # STUB_LOCK_CYCLES in soc_top


async def _toggle(sig, n, half_ns=5):
    """Toggle a (non-Clock()-managed) signal n full cycles by hand."""
    for _ in range(n):
        sig.value = 1
        await Timer(half_ns, units="ns")
        sig.value = 0
        await Timer(half_ns, units="ns")


async def _idle(dut):
    drive_dft_inactive(dut)
    dut.clk_i.value = 0
    dut.cpu_clk_i.value = 0
    dut.rst_n_i.value = 1
    dut.cpu_rst_n_i.value = 1
    for name in ("apb_psel_i", "apb_penable_i", "apb_pwrite_i", "uart_rx_i", "spi_miso_i"):
        getattr(dut, name).value = 0
    dut.apb_paddr_i.value = 0
    dut.apb_pwdata_i.value = 0
    await Timer(2, units="ns")


@cocotb.test()
async def test_functional_baseline_locks(dut):
    """Scan ports inactive: the pre-DFT behaviour (both PLL stubs lock on clk_i)."""
    await _idle(dut)
    dut.rst_n_i.value = 0
    dut.cpu_rst_n_i.value = 0
    cocotb.start_soon(Clock(dut.clk_i, PERIOD_NS, units="ns").start())
    cocotb.start_soon(Clock(dut.cpu_clk_i, PERIOD_NS, units="ns").start())
    await ClockCycles(dut.clk_i, 4)
    dut.rst_n_i.value = 1
    dut.cpu_rst_n_i.value = 1
    await ClockCycles(dut.clk_i, LOCK_CYCLES + 6)
    assert int(dut.pll_locked_o.value) == 1
    assert int(dut.cpu_pll_locked_o.value) == 1


@cocotb.test()
async def test_scan_mode_runs_on_test_clk_only(dut):
    """Functional clocks stopped: the lock counters advance on scan_clk_i alone."""
    await _idle(dut)
    dut.scan_mode_i.value = 1
    dut.scan_rst_ni.value = 0  # hold every scan-controlled reset asserted
    await Timer(5, units="ns")
    assert int(dut.pll_locked_o.value) == 0 and int(dut.cpu_pll_locked_o.value) == 0
    dut.scan_rst_ni.value = 1
    await Timer(5, units="ns")
    # 30 test-clock cycles: the 16-count lock must complete on BOTH roots.
    await _toggle(dut.scan_clk_i, LOCK_CYCLES + 6)
    assert int(dut.pll_locked_o.value) == 1, "fabric PLL reference did not run on scan_clk_i"
    assert int(dut.cpu_pll_locked_o.value) == 1, "CPU PLL reference did not run on scan_clk_i"


@cocotb.test()
async def test_functional_clocks_ignored_in_scan(dut):
    """Scan mode: clk_i / cpu_clk_i toggling must not advance anything."""
    await _idle(dut)
    dut.scan_mode_i.value = 1
    dut.scan_rst_ni.value = 0
    await Timer(5, units="ns")
    dut.scan_rst_ni.value = 1
    await Timer(5, units="ns")
    cocotb.start_soon(Clock(dut.clk_i, PERIOD_NS, units="ns").start())
    cocotb.start_soon(Clock(dut.cpu_clk_i, PERIOD_NS, units="ns").start())
    await ClockCycles(dut.clk_i, 4 * LOCK_CYCLES)
    assert int(dut.pll_locked_o.value) == 0, "clk_i advanced the lock counter in scan mode"
    assert int(dut.cpu_pll_locked_o.value) == 0, "cpu_clk_i advanced the lock counter in scan mode"


@cocotb.test()
async def test_scan_reset_overrides_functional(dut):
    """Scan mode: functional reset pins are ignored; scan_rst_ni resets asynchronously."""
    await _idle(dut)
    dut.scan_mode_i.value = 1
    dut.scan_rst_ni.value = 0
    await Timer(5, units="ns")
    dut.scan_rst_ni.value = 1
    await Timer(5, units="ns")
    await _toggle(dut.scan_clk_i, LOCK_CYCLES + 6)
    assert int(dut.pll_locked_o.value) == 1 and int(dut.cpu_pll_locked_o.value) == 1
    # Functional reset pins low across several test clocks: must change nothing.
    dut.rst_n_i.value = 0
    dut.cpu_rst_n_i.value = 0
    await _toggle(dut.scan_clk_i, 6)
    assert int(dut.pll_locked_o.value) == 1, "rst_n_i reset the PLL block in scan mode"
    assert int(dut.cpu_pll_locked_o.value) == 1, "cpu_rst_n_i reset the PLL block in scan mode"
    # Scan reset: asynchronous, no clock edge needed.
    dut.scan_rst_ni.value = 0
    await Timer(2, units="ns")
    assert int(dut.pll_locked_o.value) == 0 and int(dut.cpu_pll_locked_o.value) == 0


@cocotb.test()
async def test_internal_resets_follow_scan_reset(dut):
    """In scan mode every domain reset equals scan_rst_ni, whatever the functional side does."""
    await _idle(dut)
    soc = dut.u_soc
    dut.scan_mode_i.value = 1
    for scan_rst in (0, 1, 0, 1):
        dut.scan_rst_ni.value = scan_rst
        # Functional pins disagree with the scan reset on purpose.
        dut.rst_n_i.value = 1 - scan_rst
        dut.cpu_rst_n_i.value = 1 - scan_rst
        await Timer(2, units="ns")
        for name in ("core_rst_n", "cpu_core_rst_n", "cpu_domain_rst_n", "gpu_domain_rst_n"):
            got = int(getattr(soc, name).value)
            assert got == scan_rst, f"{name}={got}, expected scan_rst_ni={scan_rst}"


@cocotb.test()
async def test_cpu_clock_gate_forced_open(dut):
    """Scan mode opens u_cpu_cg although its functional enable is 0; functional mode does not."""
    await _idle(dut)
    soc = dut.u_soc

    async def _count_gated_edges(n_cycles):
        edges = 0
        prev = int(soc.cpu_gated_clk.value)
        for _ in range(n_cycles):
            dut.cpu_clk_i.value = 1
            dut.scan_clk_i.value = 1
            await Timer(2, units="ns")
            cur = int(soc.cpu_gated_clk.value)
            edges += int(cur and not prev)
            prev = cur
            await Timer(3, units="ns")
            dut.cpu_clk_i.value = 0
            dut.scan_clk_i.value = 0
            await Timer(5, units="ns")
            prev = int(soc.cpu_gated_clk.value)
        return edges

    # Scan mode, scan reset asserted: pmu_cpu_rst_n_cpu_sync = scan_rst_ni = 0, so the
    # functional enable cpu_gated_clk_en = ~dis_sync & sync = 0 DETERMINISTICALLY.
    # test_en must force the gate open anyway, so the gated clock follows the test
    # clock. (The en=0, test_en=0 closed-gate baseline is test_clock_gate_scan's.)
    dut.scan_mode_i.value = 1
    dut.scan_rst_ni.value = 0
    await _toggle(dut.scan_clk_i, 3)
    assert int(soc.cpu_gated_clk_en.value) == 0, "precondition: functional enable must be 0"
    assert await _count_gated_edges(8) == 8, "cpu_gated_clk did not follow scan_clk_i in scan mode"


@cocotb.test()
async def test_scan_out_placeholder_is_zero(dut):
    """scan_out_o is a defined 0 until Stage 2 insertion drives it."""
    await _idle(dut)
    dut.scan_in_i.value = 0xFF
    await Timer(2, units="ns")
    assert int(dut.scan_out_o.value) == 0
    dut.scan_mode_i.value = 1
    dut.scan_en_i.value = 1
    await _toggle(dut.scan_clk_i, 4)
    assert int(dut.scan_out_o.value) == 0
    # Return every test input to its inactive value (also exercises both toggle directions).
    dut.scan_en_i.value = 0
    dut.scan_in_i.value = 0
    dut.scan_mode_i.value = 0
    await Timer(2, units="ns")
    assert int(dut.scan_out_o.value) == 0


@cocotb.test()
async def test_cpu_macro_scan_boundary(dut):
    """j41m.4: the CPU macro's scan pins are wired from dft_ctrl / the top scan vectors, bit-exact.

    Chain indices [7:6] of scan_in_i/scan_out_o belong to u_cpu (bit 6 -> macro 0, 7 -> 1);
    scan_mode/scan_en come from the dft_ctrl nets (NOT the raw ports); the macro's own scan_out_o
    is the placeholder 0, so top scan_out_o[7:6] reads 0; test_en for the cache gates follows
    scan_mode.
    """
    await _idle(dut)
    soc = dut.u_soc
    cpu = soc.u_cpu
    # Inactive: everything 0 (bit-identical to the pre-DFT macro).
    assert int(cpu.scan_mode_i.value) == 0 and int(cpu.scan_en_i.value) == 0
    assert int(cpu.scan_in_i.value) == 0 and int(cpu.test_en_w.value) == 0
    # Data mapping: only bits 7:6 reach the macro, in order.
    for top, macro in ((0x3F, 0b00), (0x40, 0b01), (0x80, 0b10), (0xC0, 0b11), (0xFF, 0b11)):
        dut.scan_in_i.value = top
        await Timer(2, units="ns")
        assert int(cpu.scan_in_i.value) == macro, (
            f"scan_in_i=0x{top:02x}: macro saw {int(cpu.scan_in_i.value):02b}"
        )
    dut.scan_in_i.value = 0
    # Control: macro mirrors the dft_ctrl nets (pin leg here; TAP leg is dft_ctrl's own suite).
    # j41m.17: scan_en is withheld until the crypto scan-entry wipe is applied, so the scan-entry
    # protocol (Doc: tm:ch:dft-architecture 14.14) is followed: scan_mode with scan_en low, three test
    # clock edges plus one spare, THEN scan_en. Before this change the test raised both at once
    # and passed only because the previous test left the wipe pipeline settled in scan mode
    # (run alone it failed on HEAD with dft_scan_en = 0).
    dut.scan_mode_i.value = 1
    await Timer(2, units="ns")
    assert int(soc.dft_scan_mode.value) == 1 and int(cpu.scan_mode_i.value) == 1
    dut.scan_en_i.value = 1
    await _toggle(dut.scan_clk_i, 3)  # edges 1..3 of the wipe, scan_en requested all the time
    assert int(cpu.scan_en_i.value) == int(soc.dft_scan_en.value)
    await _toggle(dut.scan_clk_i, 1)  # the spare edge
    await Timer(2, units="ns")
    assert int(soc.dft_scan_en_req.value) == 1
    assert int(soc.dft_scan_en.value) == 1 and int(cpu.scan_en_i.value) == 1
    assert int(cpu.test_en_w.value) == 1, "cache clock-gate test_en must follow scan_mode"
    assert (int(dut.scan_out_o.value) >> 6) == 0, (
        "macro scan_out_o is a placeholder 0 until Stage 2"
    )
    dut.scan_en_i.value = 0
    dut.scan_mode_i.value = 0
    await Timer(2, units="ns")
    assert (
        int(cpu.scan_mode_i.value) == 0
        and int(cpu.scan_en_i.value) == 0
        and int(cpu.test_en_w.value) == 0
    )


@cocotb.test()
async def test_cpu_macro_scan_boundary_tap_leg(dut):
    """j41m.4: serial (TAP) scan reaches the CPU macro through the dft_ctrl nets, not the raw pins.

    With the scan_mode_i / scan_en_i PINS held 0, TAP serial scan makes dft_scan_mode = 1 and, in
    Shift-DR only, dft_scan_en = 1. The macro must follow those nets. test_cpu_macro_scan_boundary
    drives the pins, where the dft_ctrl nets and the raw ports are equal, so it cannot tell a macro
    wired to dft_scan_en/dft_scan_mode from one wired straight to the ports; here they differ.
    A macro fed from the raw ports would be scanned without shift enable under serial scan.
    """
    await _idle(dut)
    soc = dut.u_soc
    cpu = soc.u_cpu
    assert int(dut.scan_mode_i.value) == 0 and int(dut.scan_en_i.value) == 0, "pins must stay 0"
    drv = JtagDriver(
        dut.tck_i, dut.tms_i, dut.tdi_i, dut.trst_ni, dut.tdo_o, period_ns=11, name="tap_leg"
    )
    await drv.start()
    # Scan reset asserted (SCAN_RST=1) so the leg is independent of the PMU/reset history.
    await drv.enter_scan(sel=0, rst=1)
    await drv.goto("RTI")
    # j41m.17: the shift enable is withheld until the crypto wipe is applied: three Capture-DR
    # passes (one test edge each) plus one spare before Shift-DR (Doc: tm:ch:dft-architecture 14.14).
    # Without them this test depended on the previous test's wipe-pipeline history.
    for _ in range(4):
        await drv.goto("CAPDR")
        await drv.tick(1, 0)
    await drv.goto("RTI")
    assert int(soc.dft_scan_mode.value) == 1 and int(cpu.scan_mode_i.value) == 1, (
        "macro scan_mode_i must follow dft_scan_mode (TAP), not the scan_mode_i pin"
    )
    assert int(cpu.test_en_w.value) == 1, "cache clock-gate test_en must follow the TAP scan mode"
    assert int(soc.dft_scan_en.value) == 0 and int(cpu.scan_en_i.value) == 0, (
        "no shift enable outside Shift-DR"
    )
    await drv.goto("SHDR")
    await Timer(1, units="ns")
    assert int(dut.scan_en_i.value) == 0, "scan_en_i pin must still be 0"
    assert int(soc.dft_scan_en.value) == 1, "TAP Shift-DR must raise dft_scan_en"
    assert int(cpu.scan_en_i.value) == 1, (
        "macro scan_en_i must follow dft_scan_en (TAP), not the scan_en_i pin"
    )
    assert int(cpu.scan_mode_i.value) == 1
    await drv.goto("RTI")
    await Timer(1, units="ns")
    assert int(cpu.scan_en_i.value) == 0, "shift enable must drop when the TAP leaves Shift-DR"
    await drv.reset_tms()


@cocotb.test()
async def test_exit_scan_restores_functional(dut):
    """Leaving scan mode hands the resets back to the functional pins."""
    await _idle(dut)
    soc = dut.u_soc
    dut.scan_mode_i.value = 1
    dut.scan_rst_ni.value = 1
    dut.rst_n_i.value = 0
    await Timer(2, units="ns")
    assert int(soc.core_rst_n.value) == 1, "scan mode must ignore rst_n_i"
    dut.scan_mode_i.value = 0
    await Timer(2, units="ns")
    assert int(soc.core_rst_n.value) == 0, "functional rst_n_i must regain control"


# ---------------------------------------------------------------------------
# j41m.9: scan-mode resets while the PMU holds a domain in reset (mutant g).
# ---------------------------------------------------------------------------
PMU_CTRL_UPPER20 = 0x20008  # PMU CTRL @ 0x2000_8000 (Doc: ds:mm:memory-map)
MODE_GPU_OFF = 0x2  # pmu.sv CTRL[1:0]: CPU on, GPU off
DOM_OFF = 4  # pmu.sv pmu_dom_state_e
DOM_CPU, DOM_GPU = 0, 1  # pmu.sv N_DOM index
POWERDOWN_TIMEOUT_CLK_I_CYCLES = 6_000
_CPU_OFF_HEX = Path(__file__).parent / "pmu_cycle_fw" / "pmu_cycle.hex"  # DMA writes CPU_OFF


def _gpu_off_firmware():
    """CPU firmware at the reset PC: store MODE_GPU_OFF to PMU CTRL, then spin."""
    return [
        LUI(5, PMU_CTRL_UPPER20),
        ADDI(6, 0, MODE_GPU_OFF),
        SW(6, 5, 0),
        JAL(0, 0),  # self-loop
    ]


def _cpu_off_firmware():
    words = []
    for line in _CPU_OFF_HEX.read_text().splitlines():
        tok = line.strip()
        if tok and not tok.startswith(("//", "@")):
            words.append(int(tok, 16))
    return words


async def _power_down_domain(dut, words, dom):
    """Boot `words` as CPU firmware in functional mode and wait until the PMU has walked
    domain `dom` to DOM_OFF (reset asserted, clock gated). Returns the two clock tasks."""
    mem = dut.u_soc.u_boot_rom.mem
    assert len(words) <= len(mem)
    for i, w in enumerate(words):
        mem[i].value = w
    dut.rst_n_i.value = 0
    dut.cpu_rst_n_i.value = 0
    clk_task, cpu_clk_task = start_soc_clocks(
        dut, 7, cpu_period_ns=3
    )  # test_soc_pmu_multiclock ratio
    dut.uart_rx_i.value = 1  # idle-high line
    for _ in range(5):
        await RisingEdge(dut.clk_i)
    dut.rst_n_i.value = 1
    dut.cpu_rst_n_i.value = 1
    for _ in range(POWERDOWN_TIMEOUT_CLK_I_CYCLES):
        await RisingEdge(dut.clk_i)
        await ReadOnly()
        if int(dut.u_soc.u_pmu.dom_state_q[dom].value) == DOM_OFF:
            break
    else:
        raise TimeoutError(f"PMU domain {dom} never reached DOM_OFF")
    # Let the CPU-domain reset synchroniser (cpu_core_clk) see the asserted PMU reset.
    await ClockCycles(dut.cpu_clk_i, 6)
    return clk_task, cpu_clk_task


async def _enter_scan_keeping_pmu(dut, clk_task, cpu_clk_task):
    """Stop the functional clocks and enter scan mode with scan_rst_ni held at 1, so the PMU
    (reset by core_rst_n == scan_rst_ni in scan mode) keeps its power-down state."""
    clk_task.kill()
    cpu_clk_task.kill()
    dut.clk_i.value = 0
    dut.cpu_clk_i.value = 0
    dut.scan_rst_ni.value = 1
    dut.scan_mode_i.value = 1
    await Timer(2, units="ns")
    await _toggle(dut.scan_clk_i, 8)  # several test clocks: any synchroniser chain has settled


@cocotb.test()
async def test_scan_gpu_reset_with_pmu_gpu_off(dut):
    """In scan mode gpu_domain_rst_n follows scan_rst_ni although the PMU holds the GPU in reset."""
    await _idle(dut)
    soc = dut.u_soc
    tasks = await _power_down_domain(dut, _gpu_off_firmware(), DOM_GPU)

    # Precondition, functional mode: the PMU really holds the GPU domain in reset and that
    # reaches the net under test.
    assert int(soc.pmu_gpu_rst_n.value) == 0, "precondition: PMU must hold the GPU in reset"
    assert int(soc.gpu_domain_rst_n_func.value) == 0
    assert int(soc.gpu_domain_rst_n.value) == 0

    await _enter_scan_keeping_pmu(dut, *tasks)

    # Precondition, scan mode: the PMU state survived the entry, so the functional term is
    # still low and only the scan override can raise gpu_domain_rst_n.
    assert int(soc.u_pmu.dom_state_q[DOM_GPU].value) == DOM_OFF, "PMU lost its power-down state"
    assert int(soc.pmu_gpu_rst_n.value) == 0, "precondition: PMU must still hold the GPU in reset"
    assert int(soc.gpu_domain_rst_n_func.value) == 0, "precondition: functional term must be 0"
    assert int(soc.gpu_domain_rst_n.value) == 1, (
        "gpu_domain_rst_n ignored scan_rst_ni=1 while the PMU held the GPU in reset"
    )

    # The other direction: scan reset asserted. This also resets the PMU (reset default is
    # gpu_rst_n=1), so here the functional PMU term is HIGH and scan_rst_ni must still win.
    dut.scan_rst_ni.value = 0
    await _toggle(dut.scan_clk_i, 4)  # PMU reset is synchronous: needs test clocks to take effect
    assert int(soc.pmu_gpu_rst_n.value) == 1, (
        "precondition: PMU released the GPU (its reset default)"
    )
    assert int(soc.gpu_domain_rst_n.value) == 0, "gpu_domain_rst_n did not follow scan_rst_ni=0"
    dut.scan_rst_ni.value = 1
    await Timer(2, units="ns")
    assert int(soc.gpu_domain_rst_n.value) == 1


@cocotb.test()
async def test_scan_cpu_reset_with_pmu_cpu_off(dut):
    """In scan mode cpu_domain_rst_n follows scan_rst_ni although the PMU holds the CPU in reset."""
    await _idle(dut)
    soc = dut.u_soc
    tasks = await _power_down_domain(dut, _cpu_off_firmware(), DOM_CPU)

    assert int(soc.pmu_cpu_rst_n.value) == 0, "precondition: PMU must hold the CPU in reset"
    assert int(soc.pmu_cpu_rst_n_cpu_sync.value) == 0
    assert int(soc.cpu_domain_rst_n.value) == 0, "precondition: functional cpu_domain_rst_n low"

    await _enter_scan_keeping_pmu(dut, *tasks)

    assert int(soc.u_pmu.dom_state_q[DOM_CPU].value) == DOM_OFF, "PMU lost its power-down state"
    assert int(soc.pmu_cpu_rst_n.value) == 0, "precondition: PMU must still hold the CPU in reset"
    assert int(soc.cpu_domain_rst_n.value) == 1, (
        "cpu_domain_rst_n ignored scan_rst_ni=1 while the PMU held the CPU in reset"
    )
    dut.scan_rst_ni.value = 0
    await Timer(2, units="ns")
    assert int(soc.cpu_domain_rst_n.value) == 0, "cpu_domain_rst_n did not follow scan_rst_ni=0"
    dut.scan_rst_ni.value = 1
    await _toggle(dut.scan_clk_i, 4)
    assert int(soc.cpu_domain_rst_n.value) == 1


# ---------------------------------------------------------------------------
# Scan mode while the PMU holds the CPU in DOM_OFF: clock gate, clamp, scan exit.
# ---------------------------------------------------------------------------
# Functional-mode PMU state is the starting point of all three tests. Scan entry keeps scan_rst_ni
# at 1 (_enter_scan_keeping_pmu), so the PMU keeps DOM_OFF and only the test controls change.
DOM_ON = 0  # pmu.sv pmu_dom_state_e
WAKE_TIMEOUT_CLK_I_CYCLES = 3_000
OFF_HOLD_CLK_I_CYCLES = 300


def _assert_pmu_holds_cpu_off(soc, where):
    """The PMU state that makes the CPU domain off: DOM_OFF, clock disabled, clamp requested,
    reset asserted, no isolation-ack timeout recorded."""
    assert int(soc.u_pmu.dom_state_q[DOM_CPU].value) == DOM_OFF, f"{where}: PMU left DOM_OFF"
    assert int(soc.pmu_cpu_clk_en.value) == 0, f"{where}: pmu_cpu_clk_en must be 0"
    assert int(soc.pmu_cpu_clk_dis_sync.value) == 1, f"{where}: clock disable must reach the gate"
    assert int(soc.pmu_cpu_iso_en.value) == 1, f"{where}: pmu_cpu_iso_en must be 1"
    assert int(soc.pmu_cpu_rst_n.value) == 0, f"{where}: pmu_cpu_rst_n must be 0"
    assert int(soc.u_pmu.cpu_iso_ack_to_q.value) == 0, f"{where}: isolation-ack timeout flag set"


def _assert_clamp_active(soc, where):
    """The CPU isolation clamp and its acknowledge are both up, and the clamped outputs are 0."""
    assert int(soc.pmu_cpu_iso_en_sync.value) == 1, f"{where}: clamp request lost"
    assert int(soc.cpu_iso_clamp.value) == 1, f"{where}: cpu_iso_clamp must be 1"
    assert int(soc.cpu_iso_clamp_q.value) == 1, f"{where}: cpu_iso_clamp_q must be 1"
    assert int(soc.pmu_cpu_iso_ack.value) == 1, f"{where}: pmu_cpu_iso_ack must be 1"
    assert int(soc.cpu_dom_off.value) == 1, f"{where}: cpu_dom_off must be 1"
    for name in (
        "cpu_bridge_s_awvalid",
        "cpu_bridge_s_wvalid",
        "cpu_bridge_s_arvalid",
        "cpu_bridge_s_bready",
        "cpu_bridge_s_rready",
    ):
        assert int(getattr(soc, name).value) == 0, f"{where}: {name} not clamped to 0"
    assert int(soc.commit_valid_o.value) == 0, f"{where}: commit_valid_o not clamped to 0"


async def _scan_clk_cycles_watching_gclk(dut, n_cycles, per_cycle_check=None):
    """Run n_cycles of scan_clk_i alone (functional clocks stay 0) and return how many times
    cpu_gated_clk was high after a rising edge and low after a falling edge."""
    soc = dut.u_soc
    highs = lows = 0
    for _ in range(n_cycles):
        dut.scan_clk_i.value = 1
        await Timer(2, units="ns")
        highs += int(int(soc.cpu_gated_clk.value) == 1)
        if per_cycle_check is not None:
            per_cycle_check()
        await Timer(3, units="ns")
        dut.scan_clk_i.value = 0
        await Timer(2, units="ns")
        lows += int(int(soc.cpu_gated_clk.value) == 0)
        await Timer(3, units="ns")
    return highs, lows


@cocotb.test()
async def test_scan_cpu_clock_gate_forced_open_with_pmu_cpu_off(dut):
    """dft_test_en opens u_cpu_cg while the PMU holds the CPU off and its clock enable is 0.

    Functional mode first: the gate is really closed (cpu_gated_clk constant over many CPU
    clocks). Scan mode then: every enable term of the gate is still 0, yet cpu_gated_clk follows
    scan_clk_i, one rising and one falling edge per test clock. The functional clocks stay 0.
    Doc: ds:mod:pmu
    """
    await _idle(dut)
    soc = dut.u_soc
    clk_task, cpu_clk_task = await _power_down_domain(dut, _cpu_off_firmware(), DOM_CPU)

    # Functional precondition: PMU holds the CPU off, no gate enable term is active, test mode
    # is off, and the gated clock really is stopped while cpu_clk_i runs.
    _assert_pmu_holds_cpu_off(soc, "functional")
    assert int(soc.cpu_gated_clk_en.value) == 0
    assert int(soc.cpu_cg_en.value) == 0, "precondition: no MBIST term may open the gate"
    assert int(soc.dft_test_en.value) == 0
    levels = set()
    for _ in range(24):
        await RisingEdge(dut.cpu_clk_i)
        await Timer(1, units="ns")
        levels.add(int(soc.cpu_gated_clk.value))
    assert levels == {0}, "precondition: cpu_gated_clk must stay low while the PMU holds CPU off"

    await _enter_scan_keeping_pmu(dut, clk_task, cpu_clk_task)

    # Scan precondition: the gate enable is still 0, only test_en can open it.
    _assert_pmu_holds_cpu_off(soc, "scan")
    assert int(soc.dft_test_en.value) == 1, "dft_test_en must be 1 in scan mode"
    assert int(soc.pmu_cpu_clk_en.value) == 0
    assert int(soc.cpu_gated_clk_en.value) == 0, "precondition: functional enable must be 0"
    assert int(soc.cpu_cg_en.value) == 0, "precondition: gate enable input must be 0"
    assert int(soc.mbist_force.value) == 0
    assert int(dut.clk_i.value) == 0 and int(dut.cpu_clk_i.value) == 0

    n = 8
    highs, lows = await _scan_clk_cycles_watching_gclk(dut, n)
    assert highs == n and lows == n, (
        f"cpu_gated_clk did not follow scan_clk_i with the PMU holding CPU off: "
        f"{highs}/{n} high, {lows}/{n} low"
    )
    _assert_pmu_holds_cpu_off(soc, "scan, after the test clocks")
    assert int(soc.cpu_gated_clk_en.value) == 0


@cocotb.test()
async def test_scan_cpu_clamp_stays_active_with_pmu_cpu_off(dut):
    """The CPU clamp is not overridden by scan mode: it stays active while the gate is forced open.

    The power intent states that the PMU is not overridden in scan mode and the clamps do not
    depend on scan_mode_i, so a clamp can be active during a scan. This test fixes that
    behaviour: with the PMU in DOM_OFF, entering scan mode and clocking test clocks (cpu_gated_clk
    toggling) keeps cpu_iso_clamp, cpu_iso_clamp_q, pmu_cpu_iso_ack and cpu_dom_off at 1 on every
    test clock, the isolation-ack timeout flag clear and the PMU in DOM_OFF. The clamped outputs
    read 0 (the CPU is in reset, so this does not show a clamp acting on a live raw signal).
    Control, observed and not specified: scan_rst_ni low resets the PMU to its defaults and the
    clamp then releases; this documents the one way scan mode ends the clamp.
    Doc: ds:ch:power-intent:isolation
    """
    await _idle(dut)
    soc = dut.u_soc
    clk_task, cpu_clk_task = await _power_down_domain(dut, _cpu_off_firmware(), DOM_CPU)

    _assert_pmu_holds_cpu_off(soc, "functional")
    _assert_clamp_active(soc, "functional")
    assert int(soc.cpu_gated_clk_en.value) == 0

    await _enter_scan_keeping_pmu(dut, clk_task, cpu_clk_task)

    _assert_pmu_holds_cpu_off(soc, "scan entry")
    _assert_clamp_active(soc, "scan entry")
    assert int(soc.dft_test_en.value) == 1

    def _still_clamped():
        assert int(soc.cpu_gated_clk.value) == 1, "precondition: gated clock must be ticking"
        _assert_clamp_active(soc, "scan, gated clock ticking")
        assert int(soc.u_pmu.dom_state_q[DOM_CPU].value) == DOM_OFF
        assert int(soc.u_pmu.cpu_iso_ack_to_q.value) == 0

    highs, _ = await _scan_clk_cycles_watching_gclk(dut, 16, _still_clamped)
    assert highs == 16, "the gated clock did not tick, so the overlap was not exercised"

    # Control: scan reset asserted resets the PMU (core_rst_n follows scan_rst_ni). The PMU
    # returns to DOM_ON with the clamp request low, and the clamp and its acknowledge release.
    dut.scan_rst_ni.value = 0
    await _toggle(dut.scan_clk_i, 16)
    assert int(soc.u_pmu.dom_state_q[DOM_CPU].value) == DOM_ON
    assert int(soc.pmu_cpu_iso_en.value) == 0
    assert int(soc.cpu_iso_clamp.value) == 0, "scan reset did not release the CPU clamp"
    assert int(soc.pmu_cpu_iso_ack.value) == 0


@cocotb.test()
async def test_scan_exit_with_pmu_cpu_off_keeps_cpu_off_and_wakes(dut):
    """Leaving scan mode with the PMU still in CPU_OFF changes nothing in the CPU domain.

    After scan_mode_i returns to 0 and the functional clocks restart, over many clocks: the PMU
    stays in DOM_OFF with reset asserted and no timeout flag, cpu_domain_rst_n stays 0, the clamp
    and its acknowledge stay up, cpu_gated_clk does not change level at all (no edge, no glitch),
    and the clock enable stays 0. A later PMU CTRL write to NORMAL (backdoor on the CTRL storage
    cell, as the isolation-ack suite does; no new firmware) then walks the domain back to DOM_ON:
    reset released, clamp released, cpu_gated_clk ticking again.
    Doc: ds:mod:pmu
    """
    await _idle(dut)
    soc = dut.u_soc
    clk_task, cpu_clk_task = await _power_down_domain(dut, _cpu_off_firmware(), DOM_CPU)
    await _enter_scan_keeping_pmu(dut, clk_task, cpu_clk_task)

    _assert_pmu_holds_cpu_off(soc, "in scan")
    assert int(soc.dft_test_en.value) == 1
    assert int(soc.cpu_domain_rst_n.value) == 1, "precondition: scan released the CPU reset"
    await _scan_clk_cycles_watching_gclk(dut, 4)

    # Exit with every clock low, so no edge is lost to the clock mux or to the gate latch.
    dut.scan_clk_i.value = 0
    gclk_changes = []

    async def _watch_gclk():
        while True:
            await Edge(soc.cpu_gated_clk)
            gclk_changes.append(int(soc.cpu_gated_clk.value))

    watcher = cocotb.start_soon(_watch_gclk())
    dut.scan_mode_i.value = 0
    await Timer(2, units="ns")
    assert int(soc.dft_test_en.value) == 0, "dft_test_en must fall with scan_mode_i"
    assert int(soc.cpu_domain_rst_n.value) == 0, "CPU reset must return to the PMU's hold"
    _assert_pmu_holds_cpu_off(soc, "scan exit")

    clk_task, cpu_clk_task = start_soc_clocks(dut, 7, cpu_period_ns=3)
    for _ in range(OFF_HOLD_CLK_I_CYCLES):
        await RisingEdge(dut.clk_i)
        await ReadOnly()
        _assert_pmu_holds_cpu_off(soc, "after scan exit")
        _assert_clamp_active(soc, "after scan exit")
        assert int(soc.cpu_domain_rst_n.value) == 0, "CPU left reset after scan exit"
        assert int(soc.cpu_gated_clk_en.value) == 0
        assert int(soc.cpu_gated_clk.value) == 0, "CPU clock ran after scan exit"
    assert gclk_changes == [], f"cpu_gated_clk changed after scan exit: {gclk_changes}"
    watcher.kill()

    # Wake: the PMU still works after the scan visit.
    await RisingEdge(dut.clk_i)
    soc.u_pmu.u_regbank.regs[0].value = 0  # MODE_NORMAL
    for _ in range(WAKE_TIMEOUT_CLK_I_CYCLES):
        await RisingEdge(dut.clk_i)
        await ReadOnly()
        if int(soc.u_pmu.dom_state_q[DOM_CPU].value) == DOM_ON:
            break
    else:
        raise AssertionError("PMU did not walk the CPU domain back to DOM_ON after scan exit")
    await ClockCycles(dut.cpu_clk_i, 8)
    assert int(soc.pmu_cpu_rst_n.value) == 1 and int(soc.pmu_cpu_clk_en.value) == 1
    assert int(soc.pmu_cpu_iso_en.value) == 0
    assert int(soc.cpu_iso_clamp.value) == 0 and int(soc.pmu_cpu_iso_ack.value) == 0
    assert int(soc.cpu_domain_rst_n.value) == 1, "CPU reset not released after wake"
    seen = set()
    for _ in range(12):
        await RisingEdge(dut.cpu_clk_i)
        await Timer(1, units="ns")
        seen.add(int(soc.cpu_gated_clk.value))
    assert seen == {1}, "cpu_gated_clk does not tick after wake"
    clk_task.kill()
    cpu_clk_task.kill()


# ---------------------------------------------------------------------------
# j41m.6: crypto_accel zeroizes key/state on scan entry and exit, wired through soc_top.
# ---------------------------------------------------------------------------
# The bus-level behaviour of the wipe (real keys, real AES / SHA operations, every register class,
# mutation-checked) is test_crypto's. THIS test proves the SoC wiring: soc_top's dft_scan_mode
# reaches u_crypto, the wipe fires on the test clock that dft_clk_mux selects, and it fires on exit
# on the functional clock. Residue is DEPOSITED on the flops through the hierarchy (this wrapper
# has no CPU firmware that drives the APB ring); no scan chain exists yet (scan_out_o is a
# placeholder until Stage 2), so the readback is the same backdoor, not a shift.
def _crypto_seed(soc):
    cr = soc.u_crypto
    aes_c = hsub(cr, "g_aes", "u_aes")
    sha_c = hsub(cr, "g_sha", "u_sha")
    cr.key_q.value = 0x2B7E151628AED2A6ABF7158809CF4F3C
    cr.key_seen_q.value = 0xF
    cr.msg_q.value = (1 << 511) | 0x3243F6A8885A308D313198A2E0370734
    aes_c.s_q.value = 0x3243F6A8885A308D313198A2E0370734
    aes_c.rk_q.value = 0xD014F9A8C9EE2589E13F0CC8B6630CA6
    sha_c.hin_q.value = 0x6A09E667BB67AE853C6EF372A54FF53A510E527F9B05688C1F83D9AB5BE0CD19
    sha_c.a_q.value = 0x11111111
    sha_c.h_q.value = 0x22222222
    sha_c.w_q[0].value = 0x33333333
    sha_c.w_q[15].value = 0x44444444


def _crypto_residue(soc) -> dict[str, int]:
    cr = soc.u_crypto
    aes_c = hsub(cr, "g_aes", "u_aes")
    sha_c = hsub(cr, "g_sha", "u_sha")
    return {
        "key_q": int(cr.key_q.value),
        "key_seen_q": int(cr.key_seen_q.value),
        "msg_q": int(cr.msg_q.value),
        "aes.s_q": int(aes_c.s_q.value),
        "aes.rk_q": int(aes_c.rk_q.value),
        "sha.hin_q": int(sha_c.hin_q.value),
        "sha.a_q": int(sha_c.a_q.value),
        "sha.h_q": int(sha_c.h_q.value),
        "sha.w_q[0]": int(sha_c.w_q[0].value),
        "sha.w_q[15]": int(sha_c.w_q[15].value),
    }


def _nonzero(d: dict[str, int]) -> dict[str, str]:
    return {k: hex(v) for k, v in d.items() if v}


@cocotb.test()
async def test_scan_entry_and_exit_wipe_crypto_through_soc_top(dut):
    """Functional mode with seeded key/state residue -> scan_mode_i=1: three scan_clk_i edges later
    every seeded flop is 0 (the wipe ran on the TEST clock, with clk_i/cpu_clk_i held stopped).
    Residue seeded in scan mode is wiped again on exit, on the functional clock.
    MUTATION TARGET: u_crypto.scan_mode_i not tied to dft_scan_mode."""
    await _idle(dut)
    soc = dut.u_soc
    dut.rst_n_i.value = 0
    dut.cpu_rst_n_i.value = 0
    func_clk = cocotb.start_soon(Clock(dut.clk_i, PERIOD_NS, units="ns").start())
    cpu_clk = cocotb.start_soon(Clock(dut.cpu_clk_i, PERIOD_NS, units="ns").start())
    await ClockCycles(dut.clk_i, 4)
    dut.rst_n_i.value = 1
    dut.cpu_rst_n_i.value = 1
    await ClockCycles(dut.clk_i, LOCK_CYCLES + 6)
    assert int(dut.pll_locked_o.value) == 1
    _crypto_seed(soc)
    await Timer(1, units="ns")
    seeded = _crypto_residue(soc)
    assert all(v != 0 for v in seeded.values()), f"seed did not take: {seeded}"
    assert int(soc.u_crypto.wipe_w.value) == 0

    # --- entry: stop the functional clocks, then drive the test clock only
    func_clk.kill()
    cpu_clk.kill()
    dut.clk_i.value = 0
    dut.cpu_clk_i.value = 0
    dut.scan_mode_i.value = 1
    await Timer(2, units="ns")  # scan_mode is quasi-static: stable before the first test-clock edge
    saw_wipe = False
    for _ in range(6):
        await _toggle(dut.scan_clk_i, 1)
        if int(soc.u_crypto.wipe_w.value) == 1:
            saw_wipe = True
            break
    assert saw_wipe, "wipe_w never became visible on the test clock after scan_mode_i rose"
    await _toggle(dut.scan_clk_i, 1)  # the clearing edge
    left = _nonzero(_crypto_residue(soc))
    assert not left, f"residue after scan entry: {left}"
    await _toggle(dut.scan_clk_i, 12)
    assert int(soc.u_crypto.wipe_w.value) == 0

    # --- exit: seed again in scan mode, hand the clock back to the functional root
    _crypto_seed(soc)
    await Timer(1, units="ns")
    assert all(v != 0 for v in _crypto_residue(soc).values())
    dut.scan_mode_i.value = 0
    cocotb.start_soon(Clock(dut.clk_i, PERIOD_NS, units="ns").start())
    cocotb.start_soon(Clock(dut.cpu_clk_i, PERIOD_NS, units="ns").start())
    await ClockCycles(dut.clk_i, 6)
    left = _nonzero(_crypto_residue(soc))
    assert not left, f"residue after scan exit: {left}"


@cocotb.test()
async def test_cpu_chain_outputs_are_blocked_outside_wiped_scan_mode(dut):
    """scan_out_o[7:6] carry the CPU macro chains. They must be 0 in functional mode and before the
    scan-entry wipe is applied, like the other chains, and must still pass the chain in wiped scan mode.
    """
    await _idle(dut)
    soc = dut.u_soc

    async def pins() -> int:
        await Timer(2, units="ns")
        assert int(soc.cpu_scan_out_w.value) == 0b11, "the forced chain output is not in effect"
        return int(dut.scan_out_o.value) >> 6

    dut.tb_cpu_so_force.value = 1
    try:
        assert await pins() == 0, "functional mode: CPU chain state is visible on scan_out_o[7:6]"
        dut.scan_mode_i.value = 1
        dut.scan_en_i.value = 1
        assert await pins() == 0, "scan mode before the wipe: CPU chain state is visible"
        await _toggle(dut.scan_clk_i, 4)  # three wipe edges and the spare
        assert await pins() == 0b11, "wiped scan mode: the CPU chains no longer reach the pins"
        dut.scan_en_i.value = 0
        assert await pins() == 0b11, "capture cycles keep the chain ends visible"
        dut.scan_mode_i.value = 0
        assert await pins() == 0, "after scan exit: CPU chain state is visible"
    finally:
        dut.scan_en_i.value = 0
        dut.scan_mode_i.value = 0
        dut.tb_cpu_so_force.value = 0
