"""The scan view hold pass of cvt_wrap.tcl: hold repair only, with hold from the ports cut once."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

TCL = Path(__file__).resolve().parents[2] / "pnr/sky130/soc/plugin/librelane_plugin_cvt_sky130/tcl"

STUBS = """
proc repair_timing {args} { puts "CALL repair_timing $args" }
proc set_false_path {args} { puts "CALL set_false_path $args" }
proc all_inputs {args} { return PORTS }
"""

STOCK = "repair_timing -setup\nrepair_timing -hold -hold_margin 0.1\nrepair_timing -hold\n"


def _run(tmp_path: Path, scan_pass: str | None) -> list[str]:
    """Source cvt_wrap.tcl around a stock script that repairs setup once and hold twice."""
    (tmp_path / "env.tcl").write_text(STUBS)
    (tmp_path / "stock.tcl").write_text(STOCK)
    env = {
        "_TCL_ENV_IN": str(tmp_path / "env.tcl"),
        "CVT_PROJ_TCL": str(TCL),
        "CVT_REAL_SCRIPT": str(tmp_path / "stock.tcl"),
    }
    if scan_pass is not None:
        env["CVT_SCAN_HOLD_PASS"] = scan_pass
    result = subprocess.run(
        ["tclsh", str(TCL / "cvt_wrap.tcl")], env=env, capture_output=True, text=True, check=True
    )
    return [line[5:] for line in result.stdout.splitlines() if line.startswith("CALL ")]


pytestmark = pytest.mark.skipif(shutil.which("tclsh") is None, reason="needs tclsh")


def test_scan_pass_repairs_hold_only(tmp_path):
    """Setup repair is skipped, and the port paths are cut before the first hold repair only."""
    assert _run(tmp_path, "1") == [
        "set_false_path -hold -from PORTS",
        "repair_timing -hold -hold_margin 0.1",
        "repair_timing -hold",
    ]


def test_functional_pass_is_unchanged(tmp_path):
    """Without the switch the stock script runs as it is."""
    assert _run(tmp_path, None) == [
        "repair_timing -setup",
        "repair_timing -hold -hold_margin 0.1",
        "repair_timing -hold",
    ]
