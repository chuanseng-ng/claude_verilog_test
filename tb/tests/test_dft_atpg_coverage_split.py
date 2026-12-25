# ruff: noqa: E501
"""Tests for tools/dft/atpg/coverage_split.py (audited coverage per domain, with the dropped faults) and
chain_constraint.py (the cut constraint for falling-edge flops in a scan chain).

Doc: tm:ch:dft-architecture
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "dft" / "atpg"))

# pylint: disable=import-error,wrong-import-position
import chain_constraint  # type: ignore[import-not-found]  # noqa: E402
import coverage_split  # type: ignore[import-not-found]  # noqa: E402
import pattern_map  # type: ignore[import-not-found]  # noqa: E402

SITES = [
    "u_dut.a.cvtpin_A",
    "u_dut.b.cvtpin_SCD",
    "u_dut.u_cpu.c.cvtpin_A",
    "u_dut.m.cvtpin_D",  # D pin of a hold-masked flop: in the fault list, but wired to a constant
]
STATUS = ["D", "U", "U", "U", "D", "R", "D", "U"]
ANALYSIS = {
    "strata": [{"name": "A", "N": 1}, {"name": "D", "N": 1}],
    "records": [
        {
            "site": SITES[0],
            "stuck": 1,
            "stratum": "A",
            "group": "redundant",
            "control": False,
        },
        {
            "site": SITES[3],
            "stuck": 1,
            "stratum": "D",
            "group": "tie-off",
            "control": False,
        },
    ],
}


def dropped_row(site, inst, cls, verdict):
    """One row of dropped_faults.tsv."""
    return {
        "site": site,
        "inst": inst,
        "class": cls,
        "observed": verdict,
        "scanned": verdict,
    }


DROPPED = [
    dropped_row(SITES[3], "m", "hold-masked-capture", "testable"),
    dropped_row(SITES[3], "m", "hold-masked-capture", "unknown"),
    dropped_row("u_dut.gx", "gx", "excluded-flop-capture", "testable"),
    dropped_row("u_dut.gx", "gx", "excluded-flop-capture", "redundant"),
]


def test_dropped_faults_count_against_coverage():
    """Fabric: 3 credited (1 detected, 2 scan-pin), 3 dropped faults testable or unknown."""
    r = coverage_split.split(SITES, STATUS, ANALYSIS, dropped=DROPPED, boot=40)
    assert r["fab"]["test_coverage_pct"] == pytest.approx(50.0)
    assert r["fab"]["dropped_testable"] == 3
    assert r["cpu"]["test_coverage_pct"] == pytest.approx(50.0)
    assert r["cpu"]["unresolved"] == 1


def test_without_the_dropped_faults_the_masked_pin_is_counted_detected():
    """Negative control: with no drop list the constant-wired D pin is credited."""
    r = coverage_split.split(SITES, STATUS, ANALYSIS, boot=40)
    assert r["fab"]["detected"] == 2
    assert r["fab"]["test_coverage_pct"] == pytest.approx(100.0)


def test_skip_class_and_recheck():
    """A sampled fault that the recheck finds testable becomes an artifact; a class can be left out."""
    r = coverage_split.split(
        SITES,
        STATUS,
        ANALYSIS,
        dropped=DROPPED,
        skip=["hold-masked-capture"],
        boot=40,
    )
    assert r["fab"]["test_coverage_pct"] == pytest.approx(75.0)
    again = [{"site": SITES[0], "stuck": 1, "verdict": "testable"}]
    r = coverage_split.split(SITES, STATUS, ANALYSIS, dropped=DROPPED, recheck=again, boot=40)
    assert r["fab"]["artifact"] == pytest.approx(1.0)
    assert r["fab"]["test_coverage_pct"] == pytest.approx(100 * 3 / 7)


def test_a_fault_that_needs_a_controllable_flop_counts_by_default():
    """The counting rule of record: redundant with the capture observed, but testable if the flop can be set too."""
    row = dict(
        dropped_row("u_dut.gy", "gy", "excluded-flop-capture", "testable"), observed="redundant"
    )
    default = coverage_split.split(SITES, STATUS, ANALYSIS, dropped=[row], boot=4)
    assert default["fab"]["dropped_testable"] == 1
    lenient = coverage_split.split(SITES, STATUS, ANALYSIS, dropped=[row], mode="observed", boot=4)
    assert lenient["fab"]["dropped_testable"] == 0


def test_interval_is_not_empty_when_the_sample_has_no_artifact():
    """0 artifacts in n samples is not proof of 0: the lower end comes from the Wilson bound."""
    r = coverage_split.split(SITES, STATUS, ANALYSIS, boot=40)
    assert r["fab"]["artifact"] == 0
    assert r["fab"]["lo"] < r["fab"]["test_coverage_pct"] == r["fab"]["hi"]


def test_empty_prefix_is_one_domain():
    """A run on the macro alone: a site that carries a port name belongs to the macro too."""
    r = coverage_split.split(["y"] + SITES[1:], STATUS, ANALYSIS, cpu_prefix="", boot=4)
    assert list(r) == ["cpu"]


def test_newly_untestable_faults_count_against_a_later_run():
    """A fault that is untestable only in the later run counts against coverage."""
    later = ["U"] + STATUS[1:]
    r = coverage_split.split(SITES, later, ANALYSIS, base=STATUS, boot=40)
    assert r["fab"]["new_untestable"] == 1


NETLIST = """module t (clk, a);
 input clk;
 input a;
 sky130_fd_sc_hd__clkinv_1 i0 (.A(clk), .Y(nclk));
 sky130_fd_sc_hd__sdfxtp_1 f1 (.CLK(clk), .D(a), .SCD(a), .SCE(a), .Q(q1));
 sky130_fd_sc_hd__sdfxtp_1 f2 (.CLK(nclk), .D(q1), .SCD(q1), .SCE(a), .Q(q2));
 sky130_fd_sc_hd__dfxtn_1 f3 (.CLK_N(clk), .D(q2), .Q(q3));
endmodule
"""
CUT = """.model cut_top
.inputs a
.outputs y
.latch a u_dut.f1.cvtpin_Q 2
.latch u_dut.f1.cvtpin_Q u_dut.f2.cvtpin_Q 2
.latch u_dut.f2.cvtpin_Q u_dut.f3.cvtpin_Q 2
.names u_dut.f3.cvtpin_Q y
1 1
.end
"""


def test_falling_edge_flops_and_pairs(tmp_path):
    """A falling-edge flop behind a rising-edge flop is one pair."""
    p = tmp_path / "t.v"
    p.write_text(NETLIST)
    cells = chain_constraint.read_cells(p)
    falling = chain_constraint.falling_edge(cells, ["f1", "f2", "f3"])
    assert falling == {"f2", "f3"}
    assert chain_constraint.pairs_of([["f1", "f2", "f3"]], falling) == {"f2": "f1"}


def test_constrain_ties_the_pair_and_masks_the_lost_captures():
    """The follower takes the leader value; lost captures are tied off."""
    blif = pattern_map.parse_blif(CUT.split("\n"))
    new, info = chain_constraint.constrain(
        CUT, blif, ["f1", "f2", "f3"], {"f2", "f3"}, {"f2": "f1"}
    )
    assert info["exact_falling_captures"] == 1 and info["lost_captures"] == 2
    assert ".latch cvt_lost_capture u_dut.f1.cvtpin_Q 2" in new
    assert ".latch cvt_lost_capture cvt_follow_0 2" in new
    assert ".names u_dut.f1.cvtpin_Q u_dut.f2.cvtpin_Q\n1 1" in new
    assert ".latch u_dut.f2.cvtpin_Q u_dut.f3.cvtpin_Q 2" in new  # exact: kept
    pats, total, same = chain_constraint.follow_patterns(
        "1: 1010\n", 1, ["f1", "f2", "f3"], {"f2": "f1"}
    )
    assert (pats, total, same) == ("1: 1000\n", 1, 0)


def test_constrain_refuses_a_chain_flop_that_the_cut_does_not_have():
    """Negative control: a chain flop with no latch in the cut."""
    blif = pattern_map.parse_blif(CUT.split("\n"))
    with pytest.raises(SystemExit, match="not latches"):
        chain_constraint.constrain(CUT, blif, ["f1", "f2", "f3"], {"f2", "f9"}, {"f2": "f1"})
