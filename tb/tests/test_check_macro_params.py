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
from collections.abc import Mapping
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
    """A small repository: one CPU and one GPU instance, a config and a netlist."""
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
    """Run the check on a tree."""
    code: int = check.main(["--root", str(root)])
    return code


def digest(root: Path) -> str:
    """sha256 of the netlist of a tree."""
    return hashlib.sha256((root / NETLIST_REL).read_bytes()).hexdigest()


def test_matching_tree_passes(tmp_path: Path) -> None:
    """The control: a tree with no defect passes."""
    assert run(make_tree(tmp_path)) == 0


def test_config_without_the_override_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A config without the override builds the RTL default."""
    assert run(make_tree(tmp_path, config_param=None)) == 1
    assert f"{CONFIG_REL}: RESET_PC is built as 0x0" in capsys.readouterr().out


def test_instance_value_that_moves_fails(tmp_path: Path) -> None:
    """The instance value and the built value differ."""
    assert run(make_tree(tmp_path, instance=0x2000)) == 1


def test_netlist_with_another_reset_pc_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The committed netlist resets to another PC."""
    assert run(make_tree(tmp_path, netlist_pc=0)) == 1
    assert f"{NETLIST_REL}: RESET_PC is built as 0x0" in capsys.readouterr().out


def test_expected_netlist_mismatch_is_reported_and_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A listed mismatch is reported, not hidden."""
    root = make_tree(tmp_path, netlist_pc=0)
    (root / check.EXPECTED).write_text(
        f"{NETLIST_REL} RESET_PC 0x0 0x1000 {digest(root)}\n", encoding="utf-8"
    )
    assert run(root) == 0
    assert "EXPECTED MISMATCH" in capsys.readouterr().out


def test_expected_line_is_stale_once_the_netlist_is_fixed(tmp_path: Path) -> None:
    """A line without a mismatch fails."""
    root = make_tree(tmp_path, netlist_pc=BOOT)
    (root / check.EXPECTED).write_text(
        f"{NETLIST_REL} RESET_PC 0x0 0x1000 {digest(root)}\n", encoding="utf-8"
    )
    assert run(root) == 1


def test_expected_line_does_not_cover_another_netlist(tmp_path: Path) -> None:
    """A line covers one netlist file only."""
    root = make_tree(tmp_path, netlist_pc=0)
    (root / check.EXPECTED).write_text(
        f"{NETLIST_REL} RESET_PC 0x0 0x1000 {'0' * 64}\n", encoding="utf-8"
    )
    assert run(root) == 1


def test_netlist_line_without_digest_is_refused(tmp_path: Path) -> None:
    """A netlist line must pin the file."""
    root = make_tree(tmp_path, netlist_pc=0)
    (root / check.EXPECTED).write_text(f"{NETLIST_REL} RESET_PC 0x0 0x1000 -\n", encoding="utf-8")
    assert run(root) == 2


def test_unknown_synth_parameter_is_refused(tmp_path: Path) -> None:
    """A config cannot name a parameter that does not exist."""
    root = make_tree(tmp_path)
    cfg = {"DESIGN_NAME": "rv32i_cpu_top", "SYNTH_PARAMETERS": ["RESETPC=4096"]}
    (root / CONFIG_REL).write_text(json.dumps(cfg), encoding="utf-8")
    assert run(root) == 2


def test_uncovered_soc_macro_is_refused(tmp_path: Path) -> None:
    """A new hard macro must be added to the check."""
    root = make_tree(tmp_path)
    path = root / "pnr/sky130/soc/config.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"MACROS": {"npu_top": {}}}), encoding="utf-8")
    assert run(root) == 2


@pytest.mark.parametrize("value", [0, 0x1000, 0x8000_0004, 0xFFFF_FFFF])
def test_netlist_evaluator_reads_the_reset_value(tmp_path: Path, value: int) -> None:
    """The evaluator reads each reset value."""
    path = tmp_path / "n.v"
    path.write_text(tiny_netlist(value), encoding="utf-8")
    assert netlist.reset_pc(path) == value


def test_netlist_evaluator_refuses_an_unknown_bit(tmp_path: Path) -> None:
    """A PC bit without a reset value is an error."""
    path = tmp_path / "n.v"
    path.write_text(tiny_netlist(BOOT, unreset_bit=7), encoding="utf-8")
    with pytest.raises(netlist.NetlistError, match="unknown bits"):
        netlist.reset_pc(path)


def test_netlist_evaluator_refuses_an_unknown_cell(tmp_path: Path) -> None:
    """A cell without a model is an error."""
    path = tmp_path / "n.v"
    path.write_text(tiny_netlist(0).replace("and2_1 g0 ", "newcell_1 g0 "), encoding="utf-8")
    with pytest.raises(netlist.NetlistError, match="unknown cell type"):
        netlist.reset_pc(path)


def test_repository_passes() -> None:
    """The present tree passes."""
    assert check.main([]) == 0


def test_repository_fails_without_the_expected_list(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The ASAP7 CPU config has no override, so an empty list must fail on it."""
    empty = tmp_path / "none.txt"
    empty.write_text("", encoding="utf-8")
    assert check.main(["--expected", str(empty)]) == 1
    out = capsys.readouterr().out
    assert "FAIL: pnr/asap7/cpu/config.json: RESET_PC is built as 0x0" in out
    assert f"FAIL: {NETLIST_REL}" not in out


def test_repository_fails_without_the_config_override(tmp_path: Path) -> None:
    """Negative control on the real tree: drop the override from a copy of the Sky130 CPU config."""
    for rel in ("rtl/soc/soc_top.sv", *check.MACRO_RTL.values(), NETLIST_REL, check.EXPECTED):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    cfg = json.loads((ROOT / CONFIG_REL).read_text(encoding="utf-8"))
    del cfg["SYNTH_PARAMETERS"]
    (tmp_path / CONFIG_REL).write_text(json.dumps(cfg), encoding="utf-8")
    assert run(tmp_path) == 1


# Fail closed: whatever the check finds and cannot interpret is an error (exit 2), never a pass.

SOC_TOP_REL = "rtl/soc/soc_top.sv"
PDK_KEYS = {"PDK": "sky130A", "STD_CELL_LIBRARY": "sky130_fd_sc_hd"}
ZERO = ["RESET_PC=32'h0"]
GOOD = ["RESET_PC=32'h00001000"]


def add_rtl(root: Path, rel: str, text: str) -> None:
    """Append RTL text to a file of the tree."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    before = path.read_text(encoding="utf-8") if path.is_file() else ""
    path.write_text(before + text, encoding="utf-8")


def set_config(root: Path, cfg: Mapping[str, object], rel: str = CONFIG_REL) -> None:
    """Write one macro flow config."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"DESIGN_NAME": "rv32i_cpu_top", **cfg}), encoding="utf-8")


def test_positional_parameter_is_refused(tmp_path: Path) -> None:
    """A positional override is not skipped."""
    root = make_tree(tmp_path, config_param=None, netlist_pc=0)
    path = root / SOC_TOP_REL
    text = path.read_text(encoding="utf-8").replace(".RESET_PC (32'h00001000)", "32'h00001000")
    path.write_text(text, encoding="utf-8")
    assert run(root) == 2


@pytest.mark.parametrize("rel", [SOC_TOP_REL, "rtl/soc/other_wrapper.sv", "rtl/fpga/top.v"])
@pytest.mark.parametrize("name", ["cpu1", "i_cpu_b [1:0]", "\\cpu.b "])
def test_second_instance_is_compared(tmp_path: Path, rel: str, name: str) -> None:
    """Every instance under rtl/ is compared, whatever its name."""
    root = make_tree(tmp_path)
    inst = f"rv32i_cpu_top #(.RESET_PC(32'h2000)) {name} (.clk_i(c));"
    add_rtl(root, rel, f"module extra;\n  {inst}\nendmodule\n")
    assert run(root) == 1


def test_second_instance_with_the_same_value_passes(tmp_path: Path) -> None:
    """The control for a second instance."""
    root = make_tree(tmp_path)
    inst = "rv32i_cpu_top #(.RESET_PC(32'h1000)) cpu1 (.clk_i(c));"
    add_rtl(root, "rtl/soc/other.sv", f"module extra;\n  {inst}\nendmodule : extra\n")
    assert run(root) == 0


def test_mentions_in_comments_and_strings_are_not_instances(tmp_path: Path) -> None:
    """Comments and strings are not read."""
    root = make_tree(tmp_path)
    lines = [
        "// rv32i_cpu_top x (",
        "/* gpu_top y ( */",
        'module m; initial $display("// gpu_top");',
    ]
    text = "\n".join([*lines, "endmodule", ""])
    add_rtl(root, "rtl/soc/notes.sv", text)
    assert run(root) == 0


@pytest.mark.parametrize(
    "text",
    [
        "`define CPU_MOD rv32i_cpu_top\nmodule m; `CPU_MOD #(.RESET_PC(0)) u (.c(c)); endmodule\n",
        "module m; defparam u_soc.u_cpu.RESET_PC = 0; endmodule\n",
        "module m; rv32i_cpu_top #32 u (.clk_i(c)); endmodule\n",
        "bind some_mod rv32i_cpu_top u_x;\n",
        "`define CPU_MOD \\\n  rv32i_cpu_top\nfoo (x);\n",
    ],
    ids=["define-alias", "defparam", "delay-form", "bind-without-ports", "define-continued"],
)
def test_reference_that_cannot_be_interpreted_is_refused(tmp_path: Path, text: str) -> None:
    """Another use of the macro name is an error."""
    root = make_tree(tmp_path)
    add_rtl(root, "rtl/soc/odd.sv", text)
    assert run(root) == 2


@pytest.mark.parametrize(
    "value", ["BOOT_ADDR", "32'h800 + 32'h800", "(32'h1000)", "{16'h0, 16'h1000}", "8'h1000", ""]
)
def test_value_that_is_not_a_fitting_literal_is_refused(tmp_path: Path, value: str) -> None:
    """Names and expressions are not evaluated."""
    root = make_tree(tmp_path)
    path = root / SOC_TOP_REL
    text = path.read_text(encoding="utf-8").replace("(32'h00001000)", f"({value})")
    path.write_text("localparam BOOT_ADDR = 32'h1000;\n" + text, encoding="utf-8")
    assert run(root) == 2


@pytest.mark.parametrize("key", ["pdk::sky130*", "pdk::sky130A", "scl::sky130_fd_sc_hd"])
def test_conditional_block_that_overrides_the_value_is_applied(tmp_path: Path, key: str) -> None:
    """A matching block changes the value."""
    root = make_tree(tmp_path)
    set_config(root, {**PDK_KEYS, "SYNTH_PARAMETERS": GOOD, key: {"SYNTH_PARAMETERS": ZERO}})
    assert run(root) == 1


def test_conditional_block_can_supply_the_value(tmp_path: Path) -> None:
    """Blocks nest."""
    root = make_tree(tmp_path)
    block = {"scl::sky130_fd_sc_hd": {"SYNTH_PARAMETERS": GOOD}}
    set_config(root, {**PDK_KEYS, "pdk::sky130*": block})
    assert run(root) == 0


def test_conditional_block_of_another_pdk_is_ignored(tmp_path: Path) -> None:
    """The control: a block that does not match."""
    root = make_tree(tmp_path)
    set_config(
        root, {**PDK_KEYS, "SYNTH_PARAMETERS": GOOD, "pdk::asap7": {"SYNTH_PARAMETERS": ZERO}}
    )
    assert run(root) == 0


def test_a_later_key_wins_over_a_conditional_block(tmp_path: Path) -> None:
    """Keys apply in file order."""
    root = make_tree(tmp_path)
    set_config(
        root, {**PDK_KEYS, "pdk::sky130A": {"SYNTH_PARAMETERS": ZERO}, "SYNTH_PARAMETERS": GOOD}
    )
    assert run(root) == 0


@pytest.mark.parametrize(
    "cfg",
    [
        {"pdk::sky130*": {"SYNTH_PARAMETERS": ["RESET_PC=0"]}},
        {**PDK_KEYS, "pdk::sky130*": "dir::more.json"},
        {**PDK_KEYS, "SYNTH_PARAMETERS": "RESET_PC=4096"},
    ],
    ids=["no-pdk-key", "block-not-a-mapping", "string-not-list"],
)
def test_config_that_cannot_be_interpreted_is_refused(
    tmp_path: Path, cfg: dict[str, object]
) -> None:
    """A config that is not understood is an error."""
    root = make_tree(tmp_path)
    set_config(root, cfg)
    assert run(root) == 2


def test_config_of_an_unknown_design_is_refused(tmp_path: Path) -> None:
    """Beside a good config, a macro config whose design name is not understood is not skipped."""
    root = make_tree(tmp_path)
    set_config(root, {**PDK_KEYS, "DESIGN_NAME": "ref::$TOP"}, "pnr/sky130/gpu/config.json")
    assert run(root) == 2


def test_uncovered_macro_inside_a_conditional_block_is_refused(tmp_path: Path) -> None:
    """MACROS in a block are read too."""
    root = make_tree(tmp_path)
    cfg = {**PDK_KEYS, "pdk::sky130*": {"MACROS": {"npu_top": {}}}}
    set_config(root, cfg, "pnr/sky130/soc/config.json")
    assert run(root) == 2
