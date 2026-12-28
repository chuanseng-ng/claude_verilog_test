"""End-to-end tests of the JTAG splice of CVT.ScanInsert on a toy netlist.

The toy has a core clock, a CPU clock and a TCK behind a test-clock mux named like the one of
dft_ctrl. The real Tcl script runs in OpenROAD 26Q2. The chain checker and the shift simulator then
read the netlist that it wrote. Every negative control edits that netlist, or the input of the
script, and must fail.

Doc: cr:suite:test-cvt-scan-jtag
"""

import ast
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCAN_TCL = ROOT / "pnr/sky130/soc/plugin/librelane_plugin_cvt_sky130/tcl/scan_insert.tcl"
PLUGIN = ROOT / "pnr/sky130/soc/plugin/cvt_scan_step.py"
CHECKER = ROOT / "tools" / "dft" / "check_scan_chains.py"
SHIFT_SIM = ROOT / "tools" / "dft" / "scan_shift_sim.py"

OPENROAD = Path(
    os.environ.get(
        "CVT_SCAN_OPENROAD",
        "/nix/store/hgqrwa4687mf7n0y2x6lcgx1kj42sfga-openroad-26Q2/bin/openroad",
    )
)
PDK_REF = Path.home() / ".ciel/ciel/sky130/versions/0fe599b2afb6708d281543108caf8310912f54af"
HD = PDK_REF / "sky130A/libs.ref/sky130_fd_sc_hd"
TLEF = HD / "techlef/sky130_fd_sc_hd__nom.tlef"
CELL_LEF = HD / "lef/sky130_fd_sc_hd.lef"
CELL_LIB = HD / "lib/sky130_fd_sc_hd__tt_025C_1v80.lib"

pytestmark = pytest.mark.skipif(
    not (OPENROAD.is_file() and TLEF.is_file()), reason="needs OpenROAD 26Q2 and the sky130A PDK"
)

N_CORE, N_CPU, N_FALL, N_RISE, N_RAW = 5, 4, 3, 4, 2


def _load_strip():
    """The step's removal of the ports of insert_dft, without an import of LibreLane."""
    tree = ast.parse(PLUGIN.read_text())
    nodes = [
        n
        for n in tree.body
        if (isinstance(n, ast.FunctionDef) and n.name == "strip_tool_ports")
        or (
            isinstance(n, ast.Assign)
            and any(getattr(t, "id", "") == "_TOOL_PORT_RE" for t in n.targets)
        )
    ]
    ns = {"re": re, "Tuple": tuple, "List": list, "StepError": RuntimeError}
    exec(compile(ast.Module(nodes, []), str(PLUGIN), "exec"), ns)  # noqa: S102 - our own source
    return ns["strip_tool_ports"]


def _toy_netlist() -> str:
    """Core, CPU, JTAG (both edges) and raw-TCK flops, the wipe-done gate and the scan enable."""
    cells = [
        "sky130_fd_sc_hd__mux2_4 \\u_dft_ctrl.u_tck_mux.u_mux  (.A0(tck_i), .A1(scan_clk_i),"
        " .S(scan_mode_i), .X(tck_mux));",
        "sky130_fd_sc_hd__buf_16 \\u_dft_ctrl.u_tck_mux.u_root_buf  (.A(tck_mux), .X(tck_dft));",
        "sky130_fd_sc_hd__clkinv_1 ci (.A(tck_dft), .Y(tck_n));",
        "sky130_fd_sc_hd__mux2_1 rm (.A0(trst_ni), .A1(scan_rst_ni), .S(scan_mode_i), .X(rst_n));",
        "sky130_fd_sc_hd__and2_1 se (.A(scan_en_i), .B(crypto_wipe_done), .X(dft_scan_en));",
        "sky130_fd_sc_hd__dfrtp_2 wd (.CLK(clk_i), .D(d), .RESET_B(rst_n), .Q(crypto_wipe_done));",
        "sky130_fd_sc_hd__conb_1 t0 (.LO(scan_out_o[0]));",
        "sky130_fd_sc_hd__conb_1 t1 (.LO(scan_out_o[1]));",
    ]
    wires = ["tck_mux", "tck_dft", "tck_n", "rst_n", "dft_scan_en", "crypto_wipe_done"]

    def flop(name, clk, kind="dfrtp_2"):
        q = f"{name}_q"
        wires.append(q)
        pin = "CLK_N" if kind.startswith("dfrtn") else "CLK"
        cells.append(
            f"sky130_fd_sc_hd__{kind} {name} (.{pin}({clk}), .D(d), .RESET_B(rst_n), .Q({q}));"
        )

    for i in range(N_CORE):
        flop(f"core{i}", "clk_i")
    for i in range(N_CPU):
        flop(f"cpu{i}", "cpu_clk_i")
    for i in range(N_RISE):
        flop(f"tap_r{i}", "tck_dft")
    for i in range(N_FALL - 1):
        flop(f"tap_f{i}", "tck_n")
    flop(f"tap_f{N_FALL - 1}", "tck_dft", "dfrtn_1")  # falling through the CLK_N pin
    for i in range(N_RAW):
        flop(f"raw{i}", "tck_i")
    ports = (
        "clk_i, cpu_clk_i, tck_i, scan_clk_i, scan_mode_i, scan_en_i, trst_ni, scan_rst_ni, d, "
        "scan_in_i, scan_out_o"
    )
    decl = "".join(
        f"  input {p};\n"
        for p in [
            *("clk_i", "cpu_clk_i", "tck_i", "scan_clk_i"),
            *("scan_mode_i", "scan_en_i", "trst_ni", "scan_rst_ni", "d"),
        ]
    )
    return (
        f"module toy ({ports});\n{decl}"
        "  input [1:0] scan_in_i; output [1:0] scan_out_o;\n"
        + "".join(f"  wire {w};\n" for w in wires)
        + "".join(f"  {c}\n" for c in cells)
        + "endmodule\n"
    )


def _insert(tmp_path: Path, netlist: str, **extra):
    """Run scan_insert.tcl on the netlist. Return the process, the netlist path and the report."""
    nl_in = tmp_path / "toy.v"
    nl_in.write_text(netlist)
    nl_out, rpt = tmp_path / "out.v", tmp_path / "out.rpt"
    env = {k: v for k, v in os.environ.items() if not k.startswith("CVT_SCAN_")}
    env.update(
        CVT_SCAN_TOP="toy",
        CVT_SCAN_NL_IN=str(nl_in),
        CVT_SCAN_NL_OUT=str(nl_out),
        CVT_SCAN_REPORT=str(rpt),
        CVT_SCAN_LEFS=f"{TLEF} {CELL_LEF}",
        CVT_SCAN_LIBS=str(CELL_LIB),
        CVT_SCAN_CLOCKS="{core_clk clk_i 10} {cpu_clk cpu_clk_i 10} {tck tck_i 100}",
        CVT_SCAN_EXCL_CLKNETS="tck_i scan_clk_i",
        CVT_SCAN_EXPECT_CLK_EXCL=str(N_RAW),
        CVT_SCAN_MAX_LENGTH="100",
        CVT_SCAN_PORT_ORDER="{^clk_i$} {^cpu_clk_i$}",
        CVT_SCAN_IN_FMT="scan_in_i[%d]",
        CVT_SCAN_OUT_FMT="scan_out_o[%d]",
        CVT_SCAN_EN_NET="dft_scan_en",
        CVT_SCAN_BUF_CELL="sky130_fd_sc_hd__buf_2",
        CVT_SCAN_OUT_GATE_NET="crypto_wipe_done",
        CVT_SCAN_JTAG_CLKROOT_RX=r"u_dft_ctrl\.u_tck_mux\.",
        CVT_SCAN_JTAG_SPLICE_CLASS="^cpu_clk_i$",
        CVT_SCAN_JTAG_SEL_PORT="scan_mode_i",
        CVT_SCAN_JTAG_SE_FANOUT="2",
    )
    env.update(extra)
    r = subprocess.run(
        [str(OPENROAD), "-no_splash", "-exit", str(SCAN_TCL)],
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if r.returncode == 0:
        nl_out.write_text(_load_strip()(nl_out.read_text())[0])
    return r, nl_out, rpt


@pytest.fixture(scope="module", name="inserted")
def _inserted(tmp_path_factory):
    """The netlist and the report of one good run."""
    r, nl, rpt = _insert(tmp_path_factory.mktemp("jtag"), _toy_netlist())
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
    return nl.read_text(), rpt.read_text()


def _check(tmp_path: Path, netlist: str, n_cpu: int = N_CPU):
    """Run the chain checker with the JTAG rules."""
    nl = tmp_path / "n.v"
    nl.write_text(netlist)
    return subprocess.run(
        [
            sys.executable,
            str(CHECKER),
            str(nl),
            "--chains=2",
            "--expect-chains=2",
            "--en-net=dft_scan_en",
            "--out-gate-net=crypto_wipe_done",
            "--seg-sel-port=scan_mode_i",
            "--seg-en-net=dft_scan_en",
            "--seg-chain=1",
            "--jtag-clock-mux=tck_i,scan_clk_i",
            f"--expect-jtag-flops={N_FALL + N_RISE}",
            f"--expect-unscanned={N_RAW}",
            f"--expect-length={N_CORE + 1},{n_cpu + N_FALL + N_RISE}",
            "--explain-clk=tck_i,scan_clk_i",
        ],
        capture_output=True,
        text=True,
    )


def _sim(tmp_path: Path, netlist: str, n_cpu: int = N_CPU):
    """Run the shift simulator in both scan modes."""
    nl = tmp_path / "s.v"
    nl.write_text(netlist)
    return subprocess.run(
        [
            sys.executable,
            str(SHIFT_SIM),
            str(nl),
            f"--lib={CELL_LIB}",
            "--chains=2",
            "--clock-port=scan_clk_i",
            "--clock-port=clk_i",
            "--clock-port=cpu_clk_i",
            "--pin-mode=scan_mode_i=1,scan_en_i=1,scan_rst_ni=1,trst_ni=0,tck_i=0",
            f"--pin-length=0:{N_CORE + 1},1:{n_cpu + N_FALL + N_RISE}",
            "--tap-mode=scan_mode_i=0,scan_en_i=1,scan_rst_ni=1,trst_ni=1",
            f"--tap-length=0:{N_CORE + 1},1:{n_cpu}",
            "--force-net=crypto_wipe_done=1",
            f"--expect-tap-held={N_FALL + N_RISE}",
        ],
        capture_output=True,
        text=True,
    )


def test_splice_report_and_structure(inserted):
    """The report counts the JTAG flops and the netlist has the two muxes and the second enable."""
    netlist, rpt = inserted
    for line in (f"jtag_falling={N_FALL}", f"jtag_rising={N_RISE}", "jtag_splice_chain=1"):
        assert line in rpt
    assert f"excluded_by_clock={N_RAW}" in rpt
    for name in ("u_cvt_jtag_bypass_head", "u_cvt_jtag_bypass_tail", "u_cvt_jtag_se_0"):
        assert len(re.findall(rf"\b{name}\b", netlist)) == 1, name
    # no enable gate drives more flops than the limit (the test sets the limit to 2)
    loads = Counter(re.findall(r"\.SCE\((u_cvt_jtag_scan_en_\d+)\s*\)", netlist))
    assert sum(loads.values()) == N_FALL + N_RISE and max(loads.values()) <= 2, loads
    assert f"jtag_scan_enable_gates={len(loads)}" in rpt


def test_checker_and_shift_simulation_pass(tmp_path, inserted):
    """Both tools accept the netlist of the script in both scan modes."""
    for r in (_check(tmp_path, inserted[0]), _sim(tmp_path, inserted[0])):
        assert r.returncode == 0, r.stdout + r.stderr


def _pins(netlist: str, inst: str) -> tuple[str, dict[str, str]]:
    """Return the matched instance text and its pin map."""
    m = re.search(rf"sky130_fd_sc_hd__\w+ {re.escape(inst)}\s*\((.*?)\);", netlist, re.S)
    assert m, inst
    return m.group(0), {p: n.strip() for p, n in re.findall(r"\.(\w+)\(([^()]*)\)", m.group(1))}


def _repin(netlist: str, inst: str, **new: str) -> str:
    """Return the netlist with the given pins of one instance on other nets."""
    text, _ = _pins(netlist, inst)
    out = text
    for pin, net in new.items():
        out, k = re.subn(rf"\.{pin}\([^()]*\)", f".{pin}({net} )".replace("\\", "\\\\"), out)
        assert k == 1, (inst, pin)
    return netlist.replace(text, out)


def _mutant_se_on_shared_enable(nl: str) -> str:
    """One JTAG flop stays on the shared scan enable."""
    return _repin(nl, "tap_r1", SCE="dft_scan_en")


def _mutant_flop_skipped(nl: str) -> str:
    """One JTAG flop is bypassed: its successor takes its SCD source."""
    q = _pins(nl, "tap_r1")[1]["Q"]
    src = _pins(nl, "tap_r1")[1]["SCD"]
    return re.sub(rf"\.SCD\({re.escape(q)}\s*\)", f".SCD({src} )", nl)


def _mutant_falling_behind(nl: str) -> str:
    """The head of the falling list moves behind the CPU flops."""
    flops = {n: _pins(nl, n)[1] for n in [f"tap_f{i}" for i in range(N_FALL)]}
    head = next(n for n, p in flops.items() if p["SCD"] == "scan_in_i[1]")
    tail = _pins(nl, "u_cvt_jtag_bypass_tail")[1]
    after = re.sub(rf"\.SCD\({re.escape(flops[head]['Q'])}\s*\)", ".SCD(scan_in_i[1] )", nl)
    after = _repin(after, head, SCD=tail["A1"])
    return _repin(after, "u_cvt_jtag_bypass_tail", A1=flops[head]["Q"])


def _mutant_mux_legs_swapped(nl: str) -> str:
    """The head mux selects the JTAG flops when the port is 0."""
    p = _pins(nl, "u_cvt_jtag_bypass_head")[1]
    return _repin(nl, "u_cvt_jtag_bypass_head", A0=p["A1"], A1=p["A0"])


def _mutant_select_inverted(nl: str) -> str:
    """The tail mux takes the inverted port."""
    nl = nl.replace(
        "endmodule",
        " wire sel_n;\n sky130_fd_sc_hd__inv_2 sinv (.A(scan_mode_i), .Y(sel_n));\nendmodule",
    )
    return _repin(nl, "u_cvt_jtag_bypass_tail", S="sel_n")


@pytest.mark.parametrize(
    "mutant",
    [
        _mutant_se_on_shared_enable,
        _mutant_flop_skipped,
        _mutant_falling_behind,
        _mutant_mux_legs_swapped,
        _mutant_select_inverted,
    ],
)
def test_mutants_fail_both_tools(tmp_path, inserted, mutant):
    """Negative controls: the chain checker and the shift simulator each reject the edit."""
    bad = mutant(inserted[0])
    assert bad != inserted[0]
    for r in (_check(tmp_path, bad), _sim(tmp_path, bad)):
        assert r.returncode == 1 and "FAIL:" in r.stdout, r.stdout + r.stderr


def test_wrong_clock_excluded_count_aborts(tmp_path):
    """A test clock that is not muxed (more flops on the raw clock) stops the script."""
    r, _, _ = _insert(tmp_path, _toy_netlist(), CVT_SCAN_EXPECT_CLK_EXCL=str(N_RAW + 1))
    assert r.returncode != 0 and "clock-excluded flops" in r.stdout


def test_no_jtag_flop_aborts(tmp_path):
    """A regex that matches no clock mux stops the script: no netlist without the splice."""
    r, _, _ = _insert(tmp_path, _toy_netlist(), CVT_SCAN_JTAG_CLKROOT_RX="u_no_such_mux")
    assert r.returncode != 0 and "both must be above 0" in r.stdout


def test_reorder_with_the_splice_is_rejected(tmp_path):
    """The chain reorder does not handle the splice: the script refuses the combination."""
    r, _, _ = _insert(tmp_path, _toy_netlist(), CVT_SCAN_REORDER="1")
    assert r.returncode != 0 and "not supported with the JTAG splice" in r.stdout


def test_too_many_chains_names_the_limit(tmp_path):
    """More chains than port pairs fails with the variable to raise."""
    r, _, _ = _insert(tmp_path, _toy_netlist(), CVT_SCAN_MAX_LENGTH=str(N_CPU + 1))
    assert r.returncode != 0 and "raise CVT_SCAN_MAX_LENGTH" in r.stdout


def test_spliced_chain_above_the_length_limit_aborts(tmp_path):
    """The limit holds for the chain with its JTAG flops, not only for the chain of the tool."""
    r, _, _ = _insert(
        tmp_path, _toy_netlist(), CVT_SCAN_MAX_LENGTH=str(N_CPU + N_FALL + N_RISE - 1)
    )
    assert r.returncode != 0 and "with the JTAG flops has" in r.stdout


def test_splice_off_leaves_no_trace(tmp_path):
    """Without the variable, and the TCK tree excluded as before, no splice cell or key exists."""
    r, nl, rpt = _insert(
        tmp_path,
        _toy_netlist(),
        CVT_SCAN_JTAG_CLKROOT_RX="",
        CVT_SCAN_EXCL_CLKNETS="tck_i scan_clk_i tck_mux tck_dft tck_n",
        CVT_SCAN_EXPECT_CLK_EXCL=str(N_RAW + N_RISE + N_FALL),
    )
    assert r.returncode == 0, r.stdout[-4000:]
    assert "u_cvt_jtag" not in nl.read_text()
    assert "jtag_" not in rpt.read_text()


N_LATCH = 5


def _latch_netlist() -> str:
    """The toy netlist plus lock-up latches that share one gate cell."""
    lines = [
        "wire lg;",
        "sky130_fd_sc_hd__nand2_2 lgate (.A(tck_dft), .B(scan_mode_i), .Y(lg));",
    ]
    for i in range(N_LATCH):
        lines += [
            f"wire lq{i};",
            f"sky130_fd_sc_hd__dlxtp_1 lat{i} (.D(core0_q), .GATE(lg), .Q(lq{i}));",
        ]
    return _toy_netlist().replace("endmodule", "\n".join(lines) + "\nendmodule")


@pytest.mark.parametrize(("limit", "copies"), [("2", 2), ("16", 0)])
def test_latch_gate_copies_bound_the_load(tmp_path, limit, copies):
    """No gate cell drives more latches than the limit, and every copy has the same inputs."""
    r, nl_out, rpt = _insert(tmp_path, _latch_netlist(), CVT_SCAN_LATCH_GATE_FANOUT=limit)
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
    netlist = nl_out.read_text()
    loads = Counter(_pins(netlist, f"lat{i}")[1]["GATE"] for i in range(N_LATCH))
    assert max(loads.values()) <= max(int(limit), 2) and len(loads) == copies + 1, loads
    assert f"latch_gate_copies={copies}" in rpt.read_text()
    for k in range(1, copies + 1):
        pins = _pins(netlist, f"u_cvt_latch_gate_{k}")[1]
        assert (pins["A"], pins["B"]) == ("tck_dft", "scan_mode_i")


def test_config_case_list_matches_the_sdc():
    """The second repair pass restores exactly the case analysis that the SDC sets."""
    soc = ROOT / "pnr/sky130/soc"
    config = json.loads((soc / "config_rccal.json").read_text())
    sdc = (soc / "constraints/sky130_soc.sdc").read_text()
    m = re.search(r"foreach \{_dft_p _dft_v\} \{([^}]*)\}", sdc)
    assert m and config["CVT_RSZ_CASE_FREE_PORTS"].split() == m.group(1).split()


def _gated_netlist() -> str:
    """The toy netlist plus CPU flops on a gated clock net, placed between the ungated ones."""
    lines = [
        "wire cpu_gated_clk;",
        "sky130_fd_sc_hd__buf_16 gcb (.A(cpu_clk_i), .X(cpu_gated_clk));",
    ]
    for i in range(3):
        pins = f".CLK(cpu_gated_clk), .D(d), .RESET_B(rst_n), .Q(gated{i}_q)"
        lines += [f"wire gated{i}_q;", f"sky130_fd_sc_hd__dfrtp_2 gated{i} ({pins});"]
    return _toy_netlist().replace("endmodule", "\n".join(lines) + "\nendmodule")


def test_late_clock_flops_shift_first(tmp_path):
    """The flops of the named clock come first in their chain; the tools still pass."""
    both = "^cpu_(clk_i|gated_clk)$"  # the chain starts on the gated net after the reorder
    r, nl_out, rpt = _insert(
        tmp_path,
        _gated_netlist(),
        CVT_SCAN_SHIFT_FIRST_CLKNET_RX="^cpu_gated_clk$",
        CVT_SCAN_JTAG_SPLICE_CLASS=both,
        CVT_SCAN_PORT_ORDER="{^clk_i$} {" + both + "}",
    )
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
    netlist = nl_out.read_text()
    assert "shift_first.1=3" in rpt.read_text() or "shift_first.0=3" in rpt.read_text()
    names = [f"cpu{i}" for i in range(N_CPU)] + [f"gated{i}" for i in range(3)]
    source = {n: _pins(netlist, n)[1]["SCD"] for n in names}
    output = {_pins(netlist, n)[1]["Q"]: n for n in names}
    # walk from the CPU flop that is fed by no CPU flop: the head mux
    order = [next(n for n in names if source[n] not in output)]
    while len(order) < len(names):
        q = _pins(netlist, order[-1])[1]["Q"]
        order.append(next(n for n in names if source[n] == q))
    assert [n.startswith("gated") for n in order] == [True] * 3 + [False] * N_CPU, order
    for res in (_check(tmp_path, netlist, N_CPU + 3), _sim(tmp_path, netlist, N_CPU + 3)):
        assert res.returncode == 0, res.stdout + res.stderr


def test_late_clock_regex_that_matches_nothing_stops(tmp_path):
    """A renamed gated clock must not pass silently."""
    r, _nl, _rpt = _insert(tmp_path, _toy_netlist(), CVT_SCAN_SHIFT_FIRST_CLKNET_RX="^nope$")
    assert r.returncode != 0 and "no scan flop matches" in r.stdout + r.stderr
