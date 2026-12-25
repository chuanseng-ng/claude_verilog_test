"""unobserve_bbox.py: black-box input pins stop being observed and nothing else changes."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "dft" / "atpg"))
# pylint: disable=import-error,wrong-import-position
import unobserve_bbox as ub  # type: ignore[import-not-found]  # noqa: E402

CUT = """.model t
.inputs a b u_ram.dout[0]
.outputs y u_ram.din[0] \\
 u_ram.din[1]
.latch d q re clk 2
.names a b y
11 1
.names a u_ram.din[0]
1 1
.names b u_ram.din[1]
1 1
.names a d
1 1
.end
"""
PIN = {"kind": "pin", "name": "y"}
MAP = {"outputs": [PIN] + [{"kind": "bb", "name": f"u_ram.din[{i}]"} for i in range(2)]}


def body(text):
    """The netlist without its output list, continuation lines joined."""
    return [ln for ln in text.replace("\\\n", " ").split("\n") if not ln.startswith(".outputs")]


def test_removes_only_the_bbox_outputs():
    """Only the black-box pins leave the output list."""
    new, n = ub.unobserve(CUT, ub.bbox_outputs(MAP))
    assert n == 2
    assert ".outputs y\n" in new
    assert body(new) == body(CUT), "gates, flops and inputs stay: same fault universe"


def test_unknown_name_is_an_error():
    """A pin that the cut does not have stops the tool."""
    with pytest.raises(SystemExit):
        ub.unobserve(CUT, {"u_ram.din[7]"})


def test_main_needs_a_black_box(tmp_path):
    """A map without black-box pins stops the tool: the result would equal the input."""
    (tmp_path / "cut.blif").write_text(CUT)
    (tmp_path / "map.json").write_text(json.dumps({"outputs": [PIN]}))
    with pytest.raises(SystemExit):
        ub.main(
            ["--cut", str(tmp_path / "cut.blif"), "--map", str(tmp_path / "map.json")]
            + ["--out", str(tmp_path / "o.blif")]
        )
