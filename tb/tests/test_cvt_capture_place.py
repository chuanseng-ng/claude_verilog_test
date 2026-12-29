"""CVT.PlaceReadCapture: which cells belong to the read capture of an SRAM dout bit.

The cone walk is plain Tcl over database objects, so it runs under tclsh with stand-in objects.
Doc: tm:pd:sky130-sram-timing-views
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "pnr/sky130/soc/plugin"
TCL = PLUGIN / "librelane_plugin_cvt_sky130/tcl/capture_place.tcl"
TCLSH = shutil.which("tclsh")

# Stand-ins: each object is a command. A net lists its pins; a pin knows its instance, term name and
# direction.
FAKE_DB = r"""
proc obj {name table} { proc $name {method args} [format {return [dict get {%s} $method]} $table] }
proc cvt_plain_name {o} { $o getName }
proc master {name} { obj m_$name [list getName $name isBlock 0]; return m_$name }
proc net {name pins} { obj n_$name [list getName $name getITerms $pins] }
proc inst {name mname pins} {
    master $mname
    set all {}
    foreach {term dir netname} $pins {
        set it i_${name}_$term
        obj ${it}_t [list getName $term]
        obj $it [list getMTerm ${it}_t getInst c_$name getNet n_$netname isInputSignal [expr {$dir eq "in"}] isOutputSignal [expr {$dir eq "out"}]]
        lappend all $it
    }
    set body [format {if {$method eq "findITerm"} { set p i_%s_[lindex $args 0]; return [expr {[llength [info commands $p]] ? $p : "NULL"}] }
        return [dict get {%s} $method]} $name [list getName $name getMaster m_$mname getITerms $all]]
    proc c_$name {method args} $body
}
"""  # noqa: E501

# dout -> bypass gate -> reset gate -> data_dout_r; dout -> MBIST AND2 -> rd_q; dout -> gate -> an
# unrelated flop;
# dout -> diode. The scan data pin SCD of a capture flop must not count.
NETLIST = r"""
inst bypass sky130_fd_sc_hd__o21a_1 {A in dout  X out b}
inst rstgate sky130_fd_sc_hd__o311a_1 {A in b  X out d}
inst cap sky130_fd_sc_hd__sdfxtp_1 {D in d  Q out q_cap}
inst and2 sky130_fd_sc_hd__and2_1 {A in dout  X out a}
inst rd sky130_fd_sc_hd__sdfxtp_1 {D in a  Q out q_rd}
inst other sky130_fd_sc_hd__and2_1 {A in dout  X out o}
inst ff sky130_fd_sc_hd__dfxtp_1 {D in o  Q out q_other}
inst scanonly sky130_fd_sc_hd__sdfxtp_1 {SCD in dout  Q out q_scan}
inst diode sky130_fd_sc_hd__diode_2 {DIODE in dout}
net dout {i_bypass_A i_and2_A i_other_A i_scanonly_SCD i_diode_DIODE}
net b {i_rstgate_A}
net d {i_cap_D}
net a {i_rd_D}
net o {i_ff_D}
foreach {n real} {q_cap {u.data_dout_r[3]} q_rd {u.u_mbist_rd0.rd_q[3]} q_other {u.state_q} q_scan {u.data_dout_r[4]}} {
    obj n_$n [list getName $real getITerms {}]
}
"""  # noqa: E501


def _walk(depth: int) -> list[str]:
    assert TCLSH is not None
    source = TCL.read_text()
    proc = source[source.index("proc cvt_walk") : source.index("proc cvt_place_capture")]
    script = (
        FAKE_DB
        + NETLIST
        + proc
        + "set found [dict create]\n"
        + rf"cvt_walk n_dout {depth} 0 {{(data_dout_r|tag_dout_r|u_mbist_rd\d\.rd_q)\[}} found"
        + "\n"
        + "puts [lsort [dict keys $found]]\n"
    )
    run = subprocess.run([TCLSH], input=script, capture_output=True, text=True, check=True)
    return run.stdout.split()


@pytest.mark.skipif(TCLSH is None, reason="needs tclsh")
def test_cone_holds_the_capture_flops_and_the_gates_before_them():
    assert _walk(4) == ["and2", "bypass", "cap", "rd", "rstgate"]


@pytest.mark.skipif(TCLSH is None, reason="needs tclsh")
def test_cone_stops_at_the_depth_limit():
    assert _walk(1) == ["and2", "rd"]


def test_default_regex_matches_the_capture_nets_of_the_netlist():
    src = (PLUGIN / "cvt_scan_step.py").read_text()
    rx = re.search(r'"Q net names of the read capture flops\.",\s*default=r"([^"]+)"', src).group(1)
    for name in (
        "u_core.u_icache.data_dout_r[1][9]",
        "u_core.u_dcache.tag_dout_r[5]",
        "u_core.u_icache.gen_data_sram[1].u_data_collar.g_cmp.u_mbist_rd0.rd_q[9]",
    ):
        assert re.search(rx, name), name
    assert not re.search(rx, "u_core.u_icache.state_q[1]")


def test_step_is_gated_and_off_by_default():
    src = (PLUGIN / "cvt_scan_step.py").read_text()
    assert '"CVT.PlaceReadCapture": ["CVT_CAPTURE_PLACE"]' in src
    assert '"CVT.ReleaseReadCapture": ["CVT_CAPTURE_PLACE"]' in src
    assert "CVTPlaceReadCapture, GlobalPlacement, CVTReleaseReadCapture]" in src
    cpu = json.loads((REPO / "pnr/sky130/cpu/config.json").read_text())
    assert cpu["CVT_CAPTURE_PLACE"] is True


def _procs(script: str) -> list[str]:
    assert TCLSH is not None
    source = TCL.read_text()
    procs = source[source.index("proc cvt_band") : source.index("proc cvt_place_capture")]
    run = subprocess.run([TCLSH], input=procs + script, capture_output=True, text=True, check=True)
    return run.stdout.split("\n")[:-1]


@pytest.mark.skipif(TCLSH is None, reason="needs tclsh")
def test_band_is_on_the_edge_of_the_pin():
    """A 4 KB macro has dout0 on its bottom edge and dout1 on its top edge."""
    out = _procs("puts [cvt_band 0 100 700 80 12]\nputs [cvt_band 773 100 773 80 12]\n")
    assert out == ["20 100 88", "773 853 785"]


@pytest.mark.skipif(TCLSH is None, reason="needs tclsh")
def test_rows_band_keeps_only_rows_inside_the_band():
    rows = "{{0 0 100 10 1 N} {0 90 100 10 1 FS} {0 200 100 10 1 N} {0 260 100 10 1 N}}"
    out = _procs(f"puts [cvt_rows_band {rows} 10 200 250 50 0]\n")
    assert out == ["{10 200 50 10 1 N}"]


def test_soc_configs_place_the_capture_cells_of_the_sram_reads():
    for name in ("config.json", "config_rccal.json"):
        cfg = json.loads((REPO / "pnr/sky130/soc" / name).read_text())
        if cfg["meta"]["flow"] != "CVTClassicScan":
            continue
        assert cfg["CVT_CAPTURE_PLACE"] is True, name
        assert cfg["CVT_CAPTURE_DEPTH"] == 3, name
