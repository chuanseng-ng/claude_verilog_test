"""Report parsing and verdict of tools/dft/scan_view_sta.py.

Doc: tm:pd:sky130-soc-plugin-librelane-cvt-tcl-scan-insert
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "dft"))

import scan_view_sta  # type: ignore[import-not-found]  # noqa: E402

LOG = """max slew

Pin                                    Limit    Slew   Slack
------------------------------------------------------------
_1_/SCE                            1.50   17.19  -15.69 (VIOLATED)

max capacitance

_2_/X                              0.20    0.42   -0.22 (VIOLATED)
PATH min u_x.u_lockup.g_bit\\[0\\].u_lat/D -0.34
PATH min _3_/SCD -1.99
PATH max _4_/D -0.5
== done
"""


def test_report_is_classed_and_fails():
    """Each violation lands in its class and the scan-shift classes fail the run."""
    summary = scan_view_sta.summarise(scan_view_sta.parse_report(LOG))
    assert summary["slew"] == {"count": 1, "worst": 17.19}
    assert summary["cap"] == {"count": 1, "worst": 0.42}
    assert sorted(summary["hold"]) == ["SCD", "latchD"]
    fail_on = ["slew", "cap", "SCD", "latchD"]
    assert scan_view_sta.failures(summary, fail_on) == ["slew", "cap", "hold SCD", "hold latchD"]
    assert scan_view_sta.failures(summary, ["D", "setup"]) == ["setup"]


def test_an_unfinished_log_is_not_a_clean_report():
    """A tool that stops before the last line gives no verdict."""
    with pytest.raises(ValueError, match="completion"):
        scan_view_sta.parse_report("max slew\n")


def test_missing_macro_library_is_taken_from_this_tree():
    """A run from a removed worktree still finds the committed macro library."""
    gone = "/nowhere/pnr/sky130/cpu/macro/rv32i_cpu_top__nom_tt_025C_1v80.lib"
    assert Path(scan_view_sta.relocate(gone)).exists()
    assert scan_view_sta.relocate("/nowhere/x.lib") == "/nowhere/x.lib"
