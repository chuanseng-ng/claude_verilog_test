# ruff: noqa: E501
"""Tests for tools/dft/atpg/dropped_audit.py: is a fault that the cell-pin cut drops testable when its capture is observed?

The fixture of test_dft_atpg_site_census.py gets two more excluded flops.  One has a data net that is constant 0 by logic
(its stuck-at-0 is redundant, the negative control).  One has a data net that is 0 only because an excluded flop is tied.

Doc: tm:ch:dft-architecture
"""

import sys
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(TESTS_DIR.parents[1] / "tools" / "dft" / "atpg"))

# pylint: disable=import-error,wrong-import-position
import dropped_audit  # type: ignore[import-not-found]  # noqa: E402
import test_dft_atpg_site_census as fix  # type: ignore[import-not-found]  # noqa: E402

pytest.importorskip("pysat.solvers")

MORE = {
    "gn": ("inv_1", {"A": "b", "Y": "nb"}),
    "gz": ("and2_1", {"A": "b", "B": "nb", "X": "nz"}),  # always 0
    "x2": ("dfrtp_1", {"CLK": "clknet_0", "D": "nz", "RESET_B": "rst", "Q": "qz"}),
    "gq": ("and2_1", {"A": "a", "B": "qx", "X": "nq"}),  # 0 only while x1 is tied
    "x3": ("dfrtp_1", {"CLK": "clknet_0", "D": "nq", "RESET_B": "rst", "Q": "qq"}),
}
GONE = {"x1", "x2", "x3"}


@pytest.fixture(name="verdicts", scope="module")
def verdicts_fixture(tmp_path_factory):
    """Verdicts of every evaluated dropped fault, per mode: {mode: {(inst, pin, stuck): verdict}}."""
    tmp = tmp_path_factory.mktemp("dropped")
    full_cells = {**fix.FULL, **MORE}
    cut_cells = {k: v for k, v in full_cells.items() if k not in GONE}
    typ, pins = cut_cells["m1"]
    cut_cells["m1"] = (typ, {**pins, "D": "1'b0"})
    d, full, prep = fix.make_cut_dir(tmp)
    full.write_text(fix.verilog(full_cells))
    prep.write_text(fix.verilog(cut_cells, [("qx", 0), ("qz", 0), ("qq", 0)]))
    blif, n_buf = fix.raw_blif(cut_cells)
    (d / "cut_raw.blif").write_text(blif)
    (d / "cut_stat.rpt").write_text(f" Number of cells: {n_buf}\n $_BUF_ {n_buf}\n")
    assert fix.run_mk_cut(d, prep, "--full-netlist", str(full)) == 0
    res = dropped_audit.audit(d, [full])
    return {
        mode: {(f["inst"], f["pin"], f["stuck"]): f["verdict"] for f in res[mode]}
        for mode in ("observed", "scanned")
    }


def test_logic_in_front_of_an_excluded_flop_is_testable(verdicts):
    """gx drops out of the cut; with the data pin of x1 observed both of its faults have a test."""
    for stuck in (0, 1):
        assert verdicts["observed"]["gx", "Y", stuck] == "testable"
        assert verdicts["observed"]["gm", "Y", stuck] == "testable"
        assert verdicts["observed"]["m1", "D", stuck] == "testable"
        assert verdicts["observed"]["x1", "D", stuck] == "testable"


def test_redundant_logic_stays_redundant_when_observed(verdicts):
    """Negative control: a net that logic holds at 0 has no test for stuck-at-0, observed or not."""
    for mode in ("observed", "scanned"):
        assert verdicts[mode]["gz", "X", 0] == "redundant"
        assert verdicts[mode]["x2", "D", 0] == "redundant"
        assert verdicts[mode]["gz", "X", 1] == "testable"


def test_a_tie_of_an_excluded_flop_needs_the_scanned_mode(verdicts):
    """gq is 0 only while the excluded flop x1 is tied: free x1 and the stuck-at-0 has a test."""
    assert verdicts["observed"]["gq", "X", 0] == "redundant"
    assert verdicts["scanned"]["gq", "X", 0] == "testable"
    assert verdicts["observed"]["x3", "D", 0] == "redundant"
    assert verdicts["scanned"]["x3", "D", 0] == "testable"


def test_every_evaluated_site_has_two_verdicts(verdicts):
    """No silent drop: both stuck values of each evaluated site, and the same sites in both modes."""
    sites = {(i, p) for i, p, _ in verdicts["observed"]}
    assert len(verdicts["observed"]) == 2 * len(sites)
    assert set(verdicts["observed"]) == set(verdicts["scanned"])
    assert ("u1", "A") not in sites and ("cts0", "A") not in sites
    assert ("gr", "Y") in sites
