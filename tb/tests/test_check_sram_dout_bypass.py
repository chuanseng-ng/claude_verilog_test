"""Tests of tools/verif/check_sram_dout_bypass.py on hand-made netlists: it must fail on a defect.

Doc: tm:ch:dft-architecture
"""

import json
import pathlib
import subprocess
import sys
from typing import Any

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "tools/verif/check_sram_dout_bypass.py"
LIBERTY = """
cell (mux2) {
  pin (X) {
    function : "(A0&!S) | (A1&S)";
  }
}
cell (dff) {
  ff (IQ,IQN) {
  }
  pin (Q) {
    function : "IQ";
  }
}
cell (dffe) {
  ff (IQ,IQN) {
  }
  pin (Q) {
    function : "IQ";
  }
}
"""
PINS = {"csb0": 10, "web0": 11, "wmask0": 12, "addr0": 13, "din0": 14}
READ, HOLD, MUXED, SCAN, CLK, D = 20, 4, 21, 2, 3, 5


def cell(kind: str, **pins: int) -> dict[str, Any]:
    """Cell."""
    return {"type": kind, "connections": {name: [bit] for name, bit in pins.items()}}


def netlist(second_flop: dict[str, Any], capture_d: int = MUXED) -> dict[str, Any]:
    """One SRAM, its bypass mux, the capture flop and the second flop of the case under test."""
    inputs = {"scan_mode_i": SCAN, "clk": CLK, "hold": HOLD, "d": D, **PINS}
    ports = {name: {"direction": "input", "bits": [bit]} for name, bit in inputs.items()}
    cells = {
        "ram": cell("sky130_sram_x", **PINS, dout0=READ),
        "mux": cell("mux2", A0=READ, A1=HOLD, S=SCAN, X=MUXED),
        "capture": cell("dff", CLK=CLK, D=capture_d, Q=30),
        "second": second_flop,
    }
    return {"modules": {"t": {"ports": ports, "netnames": {}, "cells": cells}}}


@pytest.mark.parametrize(
    ("design", "expected"),
    [
        (netlist(cell("dff", CLK=CLK, D=D, Q=31)), 0),
        (netlist(cell("dff", CLK=CLK, D=D, Q=31), capture_d=READ), 1),
        (netlist(cell("dff", CLK=CLK, D=READ, Q=31)), 1),
        (netlist(cell("dffe", CLK=CLK, D=D, DE=READ, Q=31)), 1),
    ],
    ids=["bypassed", "capture_reads_macro", "second_flop_reads_macro", "enable_reads_macro"],
)
def test_checker_verdict(tmp_path: pathlib.Path, design: dict[str, Any], expected: int) -> None:
    """Test checker verdict."""
    (tmp_path / "net.json").write_text(json.dumps(design))
    (tmp_path / "cells.lib").write_text(LIBERTY)
    cmd = [sys.executable, str(SCRIPT), "--netlist", str(tmp_path / "net.json")]
    cmd += ["--liberty", str(tmp_path / "cells.lib"), "--top", "t"]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert result.returncode == expected, result.stdout + result.stderr
