"""Tests for tools/verif/check_cpu_netlist_census.py.

Doc: cr:suite:test-check-cpu-netlist-census
"""

# pylint: disable=missing-function-docstring
from __future__ import annotations

import gzip
import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "check_cpu_netlist_census", REPO_ROOT / "tools" / "verif" / "check_cpu_netlist_census.py"
)
assert _SPEC and _SPEC.loader
census = importlib.util.module_from_spec(_SPEC)
sys.modules["check_cpu_netlist_census"] = census
_SPEC.loader.exec_module(census)

_FF = "  sky130_fd_sc_hd__dfxtp_2 \\ff{i} (.CLK(clk), .D(d), .Q(q));\n"


def _netlist(with_fwd_b: bool, flops: int) -> str:
    s = "module rv32i_cpu_top (clk);\n  input clk;\n  wire \\u_core.fwd_a_sel_r[1] ;\n"
    if with_fwd_b:
        s += "  wire \\u_core.fwd_b_sel_r[1] ;\n  wire \\u_core.fwd_b_ex1c_r ;\n"
        s += "  wire \\u_core.fwd_b_ex1b2_r ;\n"
    s += "".join(_FF.format(i=i) for i in range(flops))
    return s + "endmodule\n"


def _run(tmp_path, text, *extra):
    p = tmp_path / "n.v"
    p.write_text(text)
    return census.main([str(p), *extra])


def test_good_netlist_passes(tmp_path):
    assert _run(tmp_path, _netlist(True, 5717)) == 0


def test_missing_fwd_b_nets_fire(tmp_path):
    assert _run(tmp_path, _netlist(False, 5404)) == 1


def test_flop_count_outside_band_fires(tmp_path):
    assert _run(tmp_path, _netlist(True, 4000)) == 1


def test_empty_or_non_verilog_input_is_not_a_pass(tmp_path):
    assert _run(tmp_path, "") == 2
    assert census.main([str(tmp_path / "missing.v")]) == 2


def test_pre_mbist_flop_count_is_now_out_of_band(tmp_path):
    # 4868 was the pre-c54a count; with the in-macro controller a netlist at 4868 has lost flops.
    assert _run(tmp_path, _netlist(True, 4868)) == 1


def test_netlist_without_the_sram_observe_flops_fires(tmp_path):
    # 110 short of the default centre: the cache sram_obs flops were deleted or blackboxed.
    assert _run(tmp_path, _netlist(True, 5607)) == 1


@pytest.mark.parametrize("flops, code", [(5650, 1), (5651, 0), (5801, 0), (5802, 1)])
def test_band_edges(tmp_path, flops, code):
    assert _run(tmp_path, _netlist(True, flops)) == code


def test_count_of_the_old_macro_is_now_out_of_band(tmp_path):
    assert _run(tmp_path, _netlist(True, 5409)) == 1


def test_netlist_without_the_mbist_read_data_registers_fires(tmp_path):
    # Ten collars with 32 read-data flops each.
    assert _run(tmp_path, _netlist(True, 5717 - 10 * 32)) == 1


def test_committed_macro_netlist_is_inside_the_band(tmp_path):
    p = tmp_path / "committed.v"
    with gzip.open(REPO_ROOT / "pnr/sky130/cpu/macro/rv32i_cpu_top.nl.v.gz", "rb") as fh:
        p.write_bytes(fh.read())
    assert census.main([str(p)]) == 0
