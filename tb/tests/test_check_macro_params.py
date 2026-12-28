"""Tests of tools/verif/check_macro_params.py and its netlist evaluator.

The check must fail for every way a hard macro can differ from its instance in soc_top, so each
test below builds a small tree with one defect. The last tests run it on the repository.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "verif"))

import check_macro_params as check  # type: ignore[import-not-found]  # noqa: E402
import sky130_netlist_reset as netlist  # type: ignore[import-not-found]  # noqa: E402

BOOT = 0x1000
NETLIST_REL = "pnr/sky130/cpu/macro/rv32i_cpu_top.nl.v.gz"
CONFIG_REL = "pnr/sky130/cpu/config.json"


def tiny_netlist(reset_value: int, unreset_bit: int | None = None) -> str:
    """A netlist with a 32-bit PC register whose synchronous reset value is ``reset_value``."""
    lines = [
        "module rv32i_cpu_top (clk_i, rst_n_i, apb_psel_i, apb_penable_i,",
        "                      apb_paddr_i, apb_prdata_o);",
        " input clk_i;",
        " input rst_n_i;",
        " input apb_psel_i;",
        " input apb_penable_i;",
        " input [11:0] apb_paddr_i;",
        " output [31:0] apb_prdata_o;",
    ]
    for i in range(32):
        if i == unreset_bit:
            logic = f" sky130_fd_sc_hd__buf_1 g{i} (.A(q{i}), .X(d{i}));"
        elif (reset_value >> i) & 1:
            logic = f" sky130_fd_sc_hd__or2b_1 g{i} (.A(q{i}), .B_N(rst_n_i), .X(d{i}));"
        else:
            logic = f" sky130_fd_sc_hd__and2_1 g{i} (.A(q{i}), .B(rst_n_i), .X(d{i}));"
        lines += [
            logic,
            f" sky130_fd_sc_hd__dfxtp_1 f{i} (.CLK(clk_i), .D(d{i}), .Q(q{i}));",
            f" assign apb_prdata_o[{i}] = q{i};",
        ]
    return "\n".join([*lines, "endmodule", ""])


def make_tree(
    root: Path,
    *,
    instance: int = BOOT,
    config_param: int | None = BOOT,
    netlist_pc: int = BOOT,
    expected: str = "",
) -> Path:
    files = {
        "rtl/soc/soc_top.sv": (
            "module soc_top;\n  rv32i_cpu_top #(\n"
            f"    .RESET_PC (32'h{instance:08x})\n  ) u_cpu (.clk_i(c));\n"
            "  gpu_top #(.GPU_ENABLE_COALESCE (1'b0)) u_gpu (.clk(c));\nendmodule\n"
        ),
        "rtl/cpu/rv32i_cpu_top.sv": (
            "module rv32i_cpu_top #(\n    parameter logic [31:0] RESET_PC = 32'h0\n"
            ") (input logic clk_i);\n"
            "endmodule\n"
        ),
        "rtl/gpu/gpu_top.sv": (
            "module gpu_top\n    import gpu_pkg::*;\n#(\n"
            "    parameter logic GPU_ENABLE_COALESCE = 1'b0\n)(\n"
            "  input logic clk);\nendmodule\n"
        ),
    }
    cfg: dict[str, object] = {"DESIGN_NAME": "rv32i_cpu_top"}
    if config_param is not None:
        cfg["SYNTH_PARAMETERS"] = [f"RESET_PC=32'h{config_param:08x}"]
    files[CONFIG_REL] = json.dumps(cfg)
    files[check.EXPECTED] = expected
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (root / NETLIST_REL).parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(root / NETLIST_REL, "wt", encoding="utf-8") as fh:
        fh.write(tiny_netlist(netlist_pc))
    return root


def run(root: Path) -> int:
    code: int = check.main(["--root", str(root)])
    return code


def digest(root: Path) -> str:
    return hashlib.sha256((root / NETLIST_REL).read_bytes()).hexdigest()


def test_matching_tree_passes(tmp_path: Path) -> None:
    assert run(make_tree(tmp_path)) == 0


def test_config_without_the_override_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(make_tree(tmp_path, config_param=None)) == 1
    assert f"{CONFIG_REL}: RESET_PC is built as 0x0" in capsys.readouterr().out


def test_instance_value_that_moves_fails(tmp_path: Path) -> None:
    assert run(make_tree(tmp_path, instance=0x2000)) == 1


def test_netlist_with_another_reset_pc_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(make_tree(tmp_path, netlist_pc=0)) == 1
    assert f"{NETLIST_REL}: RESET_PC is built as 0x0" in capsys.readouterr().out


def test_expected_netlist_mismatch_is_reported_and_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_tree(tmp_path, netlist_pc=0)
    (root / check.EXPECTED).write_text(
        f"{NETLIST_REL} RESET_PC 0x0 0x1000 {digest(root)}\n", encoding="utf-8"
    )
    assert run(root) == 0
    assert "EXPECTED MISMATCH" in capsys.readouterr().out


def test_expected_line_is_stale_once_the_netlist_is_fixed(tmp_path: Path) -> None:
    root = make_tree(tmp_path, netlist_pc=BOOT)
    (root / check.EXPECTED).write_text(
        f"{NETLIST_REL} RESET_PC 0x0 0x1000 {digest(root)}\n", encoding="utf-8"
    )
    assert run(root) == 1


def test_expected_line_does_not_cover_another_netlist(tmp_path: Path) -> None:
    root = make_tree(tmp_path, netlist_pc=0)
    (root / check.EXPECTED).write_text(
        f"{NETLIST_REL} RESET_PC 0x0 0x1000 {'0' * 64}\n", encoding="utf-8"
    )
    assert run(root) == 1


def test_netlist_line_without_digest_is_refused(tmp_path: Path) -> None:
    root = make_tree(tmp_path, netlist_pc=0)
    (root / check.EXPECTED).write_text(f"{NETLIST_REL} RESET_PC 0x0 0x1000 -\n", encoding="utf-8")
    assert run(root) == 2


def test_unknown_synth_parameter_is_refused(tmp_path: Path) -> None:
    root = make_tree(tmp_path)
    cfg = {"DESIGN_NAME": "rv32i_cpu_top", "SYNTH_PARAMETERS": ["RESETPC=4096"]}
    (root / CONFIG_REL).write_text(json.dumps(cfg), encoding="utf-8")
    assert run(root) == 2


def test_uncovered_soc_macro_is_refused(tmp_path: Path) -> None:
    root = make_tree(tmp_path)
    path = root / "pnr/sky130/soc/config.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"MACROS": {"npu_top": {}}}), encoding="utf-8")
    assert run(root) == 2


@pytest.mark.parametrize("value", [0, 0x1000, 0x8000_0004, 0xFFFF_FFFF])
def test_netlist_evaluator_reads_the_reset_value(tmp_path: Path, value: int) -> None:
    path = tmp_path / "n.v"
    path.write_text(tiny_netlist(value), encoding="utf-8")
    assert netlist.reset_pc(path) == value


def test_netlist_evaluator_refuses_an_unknown_bit(tmp_path: Path) -> None:
    path = tmp_path / "n.v"
    path.write_text(tiny_netlist(BOOT, unreset_bit=7), encoding="utf-8")
    with pytest.raises(netlist.NetlistError, match="unknown bits"):
        netlist.reset_pc(path)


def test_netlist_evaluator_refuses_an_unknown_cell(tmp_path: Path) -> None:
    path = tmp_path / "n.v"
    path.write_text(tiny_netlist(0).replace("and2_1 g0 ", "newcell_1 g0 "), encoding="utf-8")
    with pytest.raises(netlist.NetlistError, match="unknown cell type"):
        netlist.reset_pc(path)


def test_repository_passes() -> None:
    assert check.main([]) == 0


def test_repository_fails_without_the_expected_list(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The committed macro netlist still resets to 0, so an empty list must fail on it."""
    empty = tmp_path / "none.txt"
    empty.write_text("", encoding="utf-8")
    assert check.main(["--expected", str(empty)]) == 1
    assert f"FAIL: {NETLIST_REL}: RESET_PC is built as 0x0" in capsys.readouterr().out


def test_repository_fails_without_the_config_override(tmp_path: Path) -> None:
    """Negative control on the real tree: drop the override from a copy of the Sky130 CPU config."""
    for rel in ("rtl/soc/soc_top.sv", *check.MACRO_RTL.values(), NETLIST_REL, check.EXPECTED):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    cfg = json.loads((ROOT / CONFIG_REL).read_text(encoding="utf-8"))
    del cfg["SYNTH_PARAMETERS"]
    (tmp_path / CONFIG_REL).write_text(json.dumps(cfg), encoding="utf-8")
    assert run(tmp_path) == 1
