"""race_free.py: shadow flops against the Verilator Active-region race of the zero-delay replay.

Doc: tm:ch:dft-architecture:1814-chain2-cause
Structure tests need no tools.  The simulation test builds a 4-flop chain behind a derived clock
with Verilator and measures the chain latency: 3 without the fix (the race), 4 with it.
It is skipped when Verilator or the Sky130 models are not on the host.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PDK_VER = "0fe599b2afb6708d281543108caf8310912f54af"
ATPG = Path(__file__).resolve().parents[2] / "tools" / "dft" / "atpg"
sys.path.insert(0, str(ATPG))
import race_free  # type: ignore[import-not-found]  # noqa: E402

NETLIST = """module soc_top(si, clk, so, g_q);
  input si, clk;
  output so, g_q;
  wire n0, nx, nb, n2, n3, rn, ck, gd;
  wire one = 1'b1;
  wire zero = 1'b0;
  sky130_fd_sc_hd__mux2_1 mk (.A0(g_q), .A1(clk), .S(one), .X(ck));
  sky130_fd_sc_hd__sdfxtp_1 f0 (.CLK(ck), .D(zero), .SCD(si), .SCE(one), .Q(n0));
  sky130_fd_sc_hd__sdfxtp_1 fx (.CLK(ck), .D(zero), .SCD(n0), .SCE(one), .Q(nx));
  sky130_fd_sc_hd__dlygate4sd3_1 hb (.A(nx), .X(nb));
  sky130_fd_sc_hd__sdfxtp_1 f2 (.CLK(ck), .D(zero), .SCD(nb), .SCE(one), .Q(n2));
  sky130_fd_sc_hd__sdfxtp_1 f3 (.CLK(ck), .D(zero), .SCD(n2), .SCE(one), .Q(n3));
  sky130_fd_sc_hd__and2_1 ag (.A(nx), .B(one), .X(rn));
  sky130_fd_sc_hd__inv_1 gi (.A(g_q), .Y(gd));
  sky130_fd_sc_hd__sdfrtp_1 g (.CLK(ck), .D(gd), .SCD(zero), .SCE(zero), .RESET_B(rn), .Q(g_q));
  assign so = n3;
endmodule
"""

TB = """#include "Vmini.h"
#include "verilated.h"
#include <cstdio>
int main(int argc, char** argv) {
  Verilated::commandArgs(argc, argv); Vmini* d = new Vmini; int first = -1;
  for (int i = 0; i < 4; i++) { d->si = 0; d->clk = 0; d->eval(); d->clk = 1; d->eval(); }
  for (int t = 0; t < 12; t++) {
    d->si = (t == 0); d->clk = 0; d->eval();
    if (first < 0 && d->so) first = t;
    d->clk = 1; d->eval();
  }
  printf("LATENCY %d\\n", first); return 0; }
"""


def test_structure():
    out, info = race_free.shadow(NETLIST, ["fx", "g"])
    assert (
        ".SCD(rf_net" in out.split("sky130_fd_sc_hd__sdfxtp_1 f2")[1].split(";")[0]
    )  # data load of fx.Q moved to the shadow net
    assert (
        "sky130_fd_sc_hd__and2_1 ag (.A(nx)" in out
    )  # trigger side (async reset) keeps the original net
    assert ".RESET_B(rn)" in out and ".Q(nx)" in out  # the act-only flop itself is unchanged
    assert "rf_fx" in out and "rf_hb" in out  # shadow flop and shadow of the delay gate
    assert (
        ".D(gd)" in out.split("sky130_fd_sc_hd__sdfrtp_1 g ")[1].split(";")[0] or ".D(rf_net" in out
    )  # a flop behind a flop in the set takes shadow data
    assert info["shadow_cells"] >= 2


def test_negative_control_nothing_to_do():
    out, info = race_free.shadow(NETLIST, [])
    assert out == NETLIST and info["shadow_cells"] == 0


def test_unknown_flop_stops():
    with pytest.raises(SystemExit):
        race_free.shadow(NETLIST, ["nope"])


def _tools():
    nix = "/nix/store/xjx9zx3vaz367c7lbnvsd1isvqfkmgg7-verilator-5.048"
    vb = (
        os.environ.get("VERILATOR_BIN")
        or shutil.which("verilator")
        or (nix + "/bin/verilator" if Path(nix, "bin/verilator").exists() else None)
    )
    if vb and vb.startswith(nix):
        os.environ.setdefault("VERILATOR_ROOT", nix + "/share/verilator")
    pdk = os.environ.get("PDK_VLOG") or str(
        Path.home()
        / ".ciel/ciel/sky130/versions"
        / PDK_VER
        / "sky130A/libs.ref/sky130_fd_sc_hd/verilog"
    )
    return vb, pdk


@pytest.mark.skipif(
    not _tools()[0] or not Path(_tools()[1], "sky130_fd_sc_hd.v").exists(),
    reason="Verilator or Sky130 models missing",
)
def test_simulated_latency(tmp_path):
    vb, pdk = _tools()

    def latency(netlist: str, tag: str) -> int:
        d = tmp_path / tag
        d.mkdir()
        (d / "n.v").write_text(netlist)
        (d / "tb.cpp").write_text(TB)
        cmd = [
            vb,
            "--cc",
            "--exe",
            "--build",
            "-Wno-fatal",
            "-Wno-lint",
            "-Wno-style",
            "-Wno-TIMESCALEMOD",
            "--timing",
            "-DFUNCTIONAL",
            "-DUNIT_DELAY=",
            "--Mdir",
            str(d / "obj"),
            "--top-module",
            "soc_top",
            "--prefix",
            "Vmini",
            "-o",
            "Vmini",
            f"{pdk}/primitives.v",
            f"{pdk}/sky130_fd_sc_hd.v",
            str(d / "n.v"),
            str(d / "tb.cpp"),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-500:]
        o = subprocess.run([str(d / "obj" / "Vmini")], capture_output=True, text=True).stdout
        return int(o.split("LATENCY")[1])

    base = latency(NETLIST, "base")
    assert base == 3  # the race: the chain f0,fx,f2,f3 is one flop short (negative control)
    act = tmp_path / "act"
    act.mkdir()
    # classify the unfixed build exactly as the flow does
    r = subprocess.run(
        [sys.executable, str(ATPG / "act_only_flops.py"), str(tmp_path / "base" / "obj"), "--json"],
        capture_output=True,
        text=True,
    )
    names = json.loads(r.stdout)["act_only"]
    assert "fx" in names
    fixed, _ = race_free.shadow(NETLIST, names)
    assert latency(fixed, "fixed") == 4


LATCH_NETLIST = """module soc_top(clk, rn, q0, o0);
  input clk, rn;
  output q0, o0;
  wire d0, ld, lq, gclk;
  sky130_fd_sc_hd__inv_1 i0 (.A(q0), .Y(d0));
  sky130_fd_sc_hd__dfrtp_1 s0 (.CLK(clk), .D(d0), .RESET_B(rn), .Q(q0));
  sky130_fd_sc_hd__buf_1 b0 (.A(q0), .X(ld));
  sky130_fd_sc_hd__dlxtn_1 lat (.D(ld), .GATE_N(clk), .Q(lq));
  sky130_fd_sc_hd__and2_1 ac (.A(clk), .B(lq), .X(gclk));
  sky130_fd_sc_hd__dfrtp_1 g (.CLK(gclk), .D(d0), .RESET_B(rn), .Q(o0));
endmodule
"""


def _pin(text: str, cell: str, pin: str) -> str:
    body = text.split(cell)[1].split(";")[0]
    return body.split(f".{pin}(")[1].split(")")[0]


def test_clock_latch_d_stays_on_original_net():
    out, info = race_free.shadow(
        LATCH_NETLIST, ["s0"], keep_clock_latch_d=True, keep_own_inputs=True
    )
    assert info["clock_latch_d_kept"] == 1
    assert _pin(out, "dlxtn_1 lat ", "D") == "ld"  # trigger load: original net
    assert _pin(out, "dfrtp_1 s0 ", "D") == "d0"  # the act-only flop keeps its own input cone


def test_negative_control_old_behaviour_moves_the_latch_d():
    out, info = race_free.shadow(LATCH_NETLIST, ["s0"], keep_clock_latch_d=False)
    assert info["clock_latch_d_kept"] == 0
    assert _pin(out, "dlxtn_1 lat ", "D").startswith("rf_net")


FSM_NETLIST = """module soc_top(clk, rn, q0, q1, q2, gq, o0, o1, o2);
  input clk, rn;
  output q0, q1, q2, gq, o0, o1, o2;
  wire d0, d1, d2, a10, ld, lq, gclk, gd, e0, e1, e2;
  sky130_fd_sc_hd__inv_1 i0 (.A(q0), .Y(d0));
  sky130_fd_sc_hd__xor2_1 x1 (.A(q1), .B(q0), .X(d1));
  sky130_fd_sc_hd__and2_1 a1 (.A(q1), .B(q0), .X(a10));
  sky130_fd_sc_hd__xor2_1 x2 (.A(q2), .B(a10), .X(d2));
  sky130_fd_sc_hd__dfrtp_1 s0 (.CLK(clk), .D(d0), .RESET_B(rn), .Q(q0));
  sky130_fd_sc_hd__dfrtp_1 s1 (.CLK(clk), .D(d1), .RESET_B(rn), .Q(q1));
  sky130_fd_sc_hd__dfrtp_1 s2 (.CLK(clk), .D(d2), .RESET_B(rn), .Q(q2));
  sky130_fd_sc_hd__or3_1 o3 (.A(q0), .B(q1), .C(q2), .X(ld));
  sky130_fd_sc_hd__dlxtn_1 lat (.D(ld), .GATE_N(clk), .Q(lq));
  sky130_fd_sc_hd__and2_1 ac (.A(clk), .B(lq), .X(gclk));
  sky130_fd_sc_hd__inv_1 ig (.A(gq), .Y(gd));
  sky130_fd_sc_hd__dfrtp_1 g (.CLK(gclk), .D(gd), .RESET_B(rn), .Q(gq));
  sky130_fd_sc_hd__and2_1 ae0 (.A(q0), .B(rn), .X(e0));
  sky130_fd_sc_hd__and2_1 ae1 (.A(q1), .B(rn), .X(e1));
  sky130_fd_sc_hd__and2_1 ae2 (.A(q2), .B(rn), .X(e2));
  sky130_fd_sc_hd__dfrtp_1 ob0 (.CLK(clk), .D(e0), .RESET_B(rn), .Q(o0));
  sky130_fd_sc_hd__dfrtp_1 ob1 (.CLK(clk), .D(e1), .RESET_B(rn), .Q(o1));
  sky130_fd_sc_hd__dfrtp_1 ob2 (.CLK(clk), .D(e2), .RESET_B(rn), .Q(o2));
endmodule
"""

FSM_TB = """#include "Vmini.h"
#include "verilated.h"
#include <cstdio>
int main(int argc, char** argv) {
  Verilated::commandArgs(argc, argv); Vmini* d = new Vmini;
  d->rn = 0; d->clk = 0; d->eval(); d->clk = 1; d->eval(); d->clk = 0; d->eval();
  d->rn = 1; d->eval();
  for (int t = 0; t < 8; t++) {
    d->clk = 1; d->eval();
    printf("S%d/O%d ", d->q0 | d->q1 << 1 | d->q2 << 2, d->o0 | d->o1 << 1 | d->o2 << 2);
    d->clk = 0; d->eval();
  }
  return 0; }
"""


def _build_run(vb: str, pdk: str, d: Path, netlist: str) -> str:
    d.mkdir()
    (d / "n.v").write_text(netlist)
    (d / "tb.cpp").write_text(FSM_TB)
    cmd = [
        vb,
        "--cc",
        "--exe",
        "--build",
        "-Wno-fatal",
        "-Wno-lint",
        "-Wno-style",
        "-Wno-TIMESCALEMOD",
    ]
    cmd += ["--timing", "-DFUNCTIONAL", "-DUNIT_DELAY=", "--Mdir", str(d / "obj")]
    cmd += ["--top-module", "soc_top", "--prefix", "Vmini", "-o", "Vmini"]
    cmd += [f"{pdk}/primitives.v", f"{pdk}/sky130_fd_sc_hd.v", str(d / "n.v"), str(d / "tb.cpp")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-500:]
    return subprocess.run([str(d / "obj" / "Vmini")], capture_output=True, text=True).stdout.strip()


@pytest.mark.skipif(
    not _tools()[0] or not Path(_tools()[1], "sky130_fd_sc_hd.v").exists(),
    reason="Verilator or Sky130 models missing",
)
def test_fsm_behind_clock_gate_latch(tmp_path):
    """A counter whose state feeds a clock-gate enable latch, read by a flop through a gate."""
    vb, pdk = _tools()
    want = "S1/O0 S2/O1 S3/O2 S4/O3 S5/O4 S6/O5 S7/O6 S0/O7"
    base = _build_run(vb, pdk, tmp_path / "base", FSM_NETLIST)
    assert base.startswith("S1/O1 S2/O2")  # the race: the observer sees the new state
    r = subprocess.run(
        [sys.executable, str(ATPG / "act_only_flops.py"), str(tmp_path / "base" / "obj"), "--json"],
        capture_output=True,
        text=True,
    )
    names = json.loads(r.stdout)["act_only"]
    assert {"s0", "s1", "s2"} <= set(names)
    old, _ = race_free.shadow(FSM_NETLIST, names, keep_clock_latch_d=False)
    old_run = _build_run(vb, pdk, tmp_path / "old", old)
    assert old_run != want and old_run.startswith("S2/")  # negative control: the counter mis-steps
    fixed, info = race_free.shadow(FSM_NETLIST, names)
    assert info["clock_latch_d_kept"] == 1
    assert _build_run(vb, pdk, tmp_path / "fixed", fixed) == want


def test_shadow_of_a_flattened_macro_cell_is_an_escaped_name():
    """A cell of a flattened macro has a dot in its name.

    So its shadow copy needs an escaped identifier.
    """
    text = (
        "module soc_top (clk, d, y);\n"
        "  sky130_fd_sc_hd__dfxtp_1 _1_ (.CLK(clk), .D(d), .Q(q1));\n"
        "  sky130_fd_sc_hd__buf_1 \\u_cpu._2_ (.A(q1), .X(\\u_cpu.n ));\n"
        "  sky130_fd_sc_hd__dfxtp_1 \\u_cpu._3_ (.CLK(clk), .D(\\u_cpu.n ), .Q(y));\n"
        "endmodule\n"
    )
    out, info = race_free.shadow(text, ["_1_"])
    assert info["shadow_cells"] == 2
    assert "sky130_fd_sc_hd__dfxtp_1 rf__1_ (" in out
    assert "sky130_fd_sc_hd__buf_1 \\rf_u_cpu._2_  (" in out
