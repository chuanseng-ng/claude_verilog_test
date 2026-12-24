# ruff: noqa: E501
"""Tests for the fault-site census of the cell-pin ATPG cut: tools/dft/atpg/site_census.py and its call in mk_cut.py.

The fixture is a small netlist with one excluded flop, one hold-masked flop, one cell with no load, a reset buffer of the
excluded flop and a clock-tree buffer.  The `cut_raw.blif` is written here in the form Yosys gives, so no Yosys is needed.

Doc: tm:ch:dft-architecture
"""

import json
import shutil
import sys
from pathlib import Path

import pytest

ATPG_DIR = Path(__file__).resolve().parents[2] / "tools" / "dft" / "atpg"
sys.path.insert(0, str(ATPG_DIR))

# pylint: disable=import-error,wrong-import-position
import mk_cut  # type: ignore[import-not-found]  # noqa: E402
import site_census  # type: ignore[import-not-found]  # noqa: E402

PFX = "sky130_fd_sc_hd__"

# cell -> (inputs, outputs, cover rows of each output)
CELLS = {
    "and2_1": (["A", "B"], ["X"], ["11 1"]),
    "or2_1": (["A", "B"], ["X"], ["1- 1", "-1 1"]),
    "inv_1": (["A"], ["Y"], ["0 1"]),
    "clkbuf_1": (["A"], ["X"], ["1 1"]),
    "dlygate4sd3_1": (["A"], ["X"], ["1 1"]),
    "dfrtp_1": (["CLK", "D", "RESET_B"], ["Q"], []),
    "sdfxtp_1": (["CLK", "D", "SCD", "SCE"], ["Q"], []),
    "diode_2": (["DIODE"], [], []),
}

# instance -> (cell, pin -> net); the netlist before the ATPG exclusions
FULL = {
    "cts0": ("clkbuf_1", {"A": "clk", "X": "clknet_0"}),
    "g1": ("and2_1", {"A": "a", "B": "qx", "X": "n1"}),
    "gx": ("inv_1", {"A": "b", "Y": "nx"}),
    "gr": ("inv_1", {"A": "rst", "Y": "rstn"}),
    "x1": ("dfrtp_1", {"CLK": "clknet_0", "D": "nx", "RESET_B": "rstn", "Q": "qx"}),
    "gm": ("inv_1", {"A": "a", "Y": "nm"}),
    "m1": (
        "sdfxtp_1",
        {"CLK": "clknet_0", "D": "nm", "SCD": "q1", "SCE": "se", "Q": "qm"},
    ),
    "f1": (
        "sdfxtp_1",
        {"CLK": "clknet_0", "D": "n1", "SCD": "a", "SCE": "se", "Q": "q1"},
    ),
    "u1": ("and2_1", {"A": "a", "B": "b"}),
    "g2": ("or2_1", {"A": "q1", "B": "qm", "X": "y"}),
}
N_PINS = 31
EXCLUDED = {"x1"}
MASKED = {"m1"}


def libcells():
    """A Liberty model file in the form Yosys writes it."""
    out = []
    for name, (ins, outs, _) in CELLS.items():
        body = [f"  input {p};" for p in ins] + [f"  output {p};" for p in outs]
        if name.endswith(("dfrtp_1", "sdfxtp_1")):
            body.append("  \\$_DFF_P_ _0_ (.C(CLK), .D(D), .Q(Q));")
        out.append(
            f"module {PFX}{name}({', '.join(ins + outs)});\n" + "\n".join(body) + "\nendmodule\n"
        )
    return "\n".join(out)


def verilog(cells, assigns=()):
    """Module `top` with the given cells."""
    lines = ["module top (a, b, clk, rst, se, y);"]
    lines += [f" input {p};" for p in ("a", "b", "clk", "rst", "se")] + [" output y;"]
    for inst, (typ, pins) in cells.items():
        conn = ", ".join(f".{p}({n})" for p, n in pins.items())
        lines.append(f" {PFX}{typ} {inst} ({conn});")
    lines += [f" assign {n}  = 1'b{v};" for n, v in assigns]
    return "\n".join(lines) + "\nendmodule\n"


def prepped():
    """The netlist as netlist_prep.py leaves it."""
    cells = {k: v for k, v in FULL.items() if k not in EXCLUDED}
    for m in MASKED:
        typ, pins = cells[m]
        cells[m] = (typ, {**pins, "D": "1'b0"})
    return cells


def raw_blif(cells):
    """The cell-pin cut as Yosys writes it: a $_BUF_ on every port of every wrapped cell."""
    body, latches, n_buf = [], [], 0

    def buf(a, y):
        nonlocal n_buf
        n_buf += 1
        body.append(f".gate $_BUF_ A={a} Y={y}")

    def outer(net):
        if net.startswith("1'b"):
            return "$true" if net[-1] == "1" else "$false"
        if net == "qx":
            return "$false"  # the excluded flop's Q, tied to 0 by the prep pass
        return net if net in ("a", "b", "clk", "rst", "se", "y") else f"u_dut.{net}"

    for inst, (typ, pins) in cells.items():
        ins, outs, rows = CELLS[typ]
        cts = typ == "clkbuf_1"
        core = {p: f"u_dut.{inst}.cvtpin_{p}" for p in ins + outs}
        for p in ins:
            if p == "CLK":
                continue
            if cts:
                core[p] = outer(pins[p])
            else:
                buf(outer(pins[p]), core[p])
        if rows:
            body.append(
                ".names "
                + " ".join(core[p] for p in ins)
                + f" {core[outs[0]] if not cts else outer(pins[outs[0]])}"
            )
            body.extend(rows)
        else:
            d_in = core["D"]
            if "SCE" in core:  # the scan mux of the flop keeps SCD and SCE in the D cone
                d_in = f"{inst}_mux"
                body.append(f".names {core['D']} {core['SCD']} {core['SCE']} {d_in}")
                body.extend(["1-0 1", "-11 1"])
            latches.append(f".latch {d_in} {core['Q']} re {outer(pins['CLK'])} 2")
        if not cts:
            for p in outs:
                buf(core[p], outer(pins[p]) if p in pins else f"u_dut.{inst}.{p}")
    head = [".model cut_top", ".inputs a b clk rst se", ".outputs y"]
    return "\n".join(head + latches + body + [".end"]) + "\n", n_buf


def make_cut_dir(tmp_path):
    """A DIR as a previous Yosys run of mk_cut.py leaves it, plus the two netlists."""
    d = tmp_path / "cut"
    d.mkdir()
    full = tmp_path / "full.v"
    full.write_text(verilog(FULL))
    prep = tmp_path / "prep.v"
    prep.write_text(verilog(prepped(), [("qx", 0)]))
    blif, n_buf = raw_blif(prepped())
    (d / "cut_raw.blif").write_text(blif)
    (d / "libcells.v").write_text(libcells())
    (d / "cut_stat.rpt").write_text(f"   Number of cells:  {n_buf}\n     $_BUF_ {n_buf}\n")
    return d, full, prep


def run_mk_cut(d, prep, *extra):
    """Run the post-processing of mk_cut.py on a prepared directory."""
    return mk_cut.main(
        [str(prep), "--top", "top", "--out", str(d), "--cellpin", "--skip-yosys"]
        + ["--yosys", shutil.which("true") or "true", "--lib", "unused", *extra]
    )


def read_tsv(path):
    """Rows of the report as dicts."""
    lines = path.read_text().splitlines()
    head = lines[0].split("\t")
    return [dict(zip(head, ln.split("\t"))) for ln in lines[1:]]


def by_site(rows):
    """Rows keyed by (instance, pin)."""
    return {(r["inst"], r["pin"]): r for r in rows}


def test_mk_cut_reports_every_dropped_site(tmp_path):
    """No silent drop: the cell with no load is dropped by the cut and must be in the report."""
    d, _, prep = make_cut_dir(tmp_path)
    assert run_mk_cut(d, prep) == 0
    rows = by_site(read_tsv(d / "cut_dropped.tsv"))
    for pin in ("A", "B", "X"):
        assert rows[("u1", pin)]["class"] == "truly-unconnected"


def test_mk_cut_classes_and_sum(tmp_path):
    """Each class, and kept plus dropped is the total."""
    d, full, prep = make_cut_dir(tmp_path)
    assert run_mk_cut(d, prep, "--full-netlist", str(full)) == 0
    c = json.loads((d / "cut_info.json").read_text())["site_census"]
    assert c["total"] == N_PINS
    got = {k: v["all"] for k, v in c["classes"].items()}
    assert got == {
        "kept": 13,
        "excluded-flop-capture": 5,  # gx A Y; x1 D RESET_B Q
        "hold-masked-capture": 3,  # gm A Y; m1 D
        "clock-or-reset": 7,  # cts0 A X; three CLK pins; gr A Y
        "truly-unconnected": 3,  # u1
        "other": 0,
    }
    assert c["kept"] + c["dropped"] == c["total"]
    rows = by_site(read_tsv(d / "cut_dropped.tsv"))
    assert rows[("m1", "D")]["listed"] == "1"  # ATPG saw a constant on this pin
    assert rows[("gx", "Y")]["listed"] == "0"
    assert rows[("gr", "Y")]["detail"] == "reset of an excluded flop"
    assert ("g1", "A") not in rows


def test_census_fails_on_a_site_with_no_pin_buffer(tmp_path):
    """Negative control: take one pin buffer out of the cut; the counts no longer agree and the tool must fail."""
    d, full, prep = make_cut_dir(tmp_path)
    blif = (d / "cut_raw.blif").read_text()
    cut = blif.replace(".gate $_BUF_ A=u_dut.u1.cvtpin_X Y=u_dut.u1.X\n", "")
    assert cut != blif
    (d / "cut_raw.blif").write_text(cut)
    (d / "cut_stat.rpt").write_text(
        (d / "cut_stat.rpt").read_text().replace("$_BUF_ ", "$_BUF_ 0 ")
    )
    (d / "netlist_cellpin.v").write_text(mk_cut.unwrap_cts_cells(prep.read_text())[0])
    live = [ln.split()[3][2:] for ln in cut.splitlines() if ln.startswith(".gate $_BUF_")]
    (d / "cut_sites.txt").write_text("\n".join(live) + "\n")
    with pytest.raises(site_census.CensusError, match="no pin buffer"):
        site_census.census(d, [full])


def test_census_fails_on_an_unknown_listed_site(tmp_path):
    """Negative control: a name in cut_sites.txt with no pin buffer."""
    d, full, prep = make_cut_dir(tmp_path)
    assert run_mk_cut(d, prep, "--full-netlist", str(full)) == 0
    with open(d / "cut_sites.txt", "a", encoding="utf-8") as f:
        f.write("u_dut.nowhere.cvtpin_A\n")
    with pytest.raises(site_census.CensusError, match="not a pin buffer"):
        site_census.census(d, [full])


def test_census_fails_when_the_netlists_do_not_correspond(tmp_path):
    """A full netlist that is not the source of the cut would give wrong classes."""
    d, full, prep = make_cut_dir(tmp_path)
    assert run_mk_cut(d, prep, "--full-netlist", str(full)) == 0
    full.write_text(full.read_text().replace(".B(qx), .X(n1)", ".B(b), .X(n1)"))
    with pytest.raises(site_census.CensusError, match="differ"):
        site_census.census(d, [full])


def test_diode_pins_are_counted_apart(tmp_path):
    """Antenna diodes are physical cells, not fault sites."""
    d, full, prep = make_cut_dir(tmp_path)
    full.write_text(
        full.read_text().replace("endmodule", f" {PFX}diode_2 ANT_1 (.DIODE(a));\nendmodule")
    )
    assert run_mk_cut(d, prep, "--full-netlist", str(full)) == 0
    c = json.loads((d / "cut_info.json").read_text())["site_census"]
    assert c["total"] == N_PINS and c["physical_diode_cells"] == 1


def test_delay_cell_is_not_a_latch(tmp_path):
    """A `dly*` buffer on the path to an excluded flop is combinational: the walk must go through it."""
    d, full, prep = make_cut_dir(tmp_path)
    cells = {
        **FULL,
        "dg": ("dlygate4sd3_1", {"A": "nx", "X": "nxd"}),
        "x1": ("dfrtp_1", {**FULL["x1"][1], "D": "nxd"}),
    }
    kept = {**prepped(), "dg": cells["dg"]}
    full.write_text(verilog(cells))
    prep.write_text(verilog(kept, [("qx", 0)]))
    blif, n_buf = raw_blif(kept)
    (d / "cut_raw.blif").write_text(blif)
    (d / "cut_stat.rpt").write_text(f"   Number of cells:  {n_buf}\n     $_BUF_ {n_buf}\n")
    assert run_mk_cut(d, prep, "--full-netlist", str(full)) == 0
    rows = by_site(read_tsv(d / "cut_dropped.tsv"))
    assert rows[("gx", "Y")]["class"] == "excluded-flop-capture"
    assert rows[("dg", "X")]["class"] == "excluded-flop-capture"


@pytest.mark.parametrize("pin", ["D", "RESET_B"])
def test_excluded_flop_pins_are_not_lost(tmp_path, pin):
    """The pins of a flop that the prep pass removes are not in the ATPG netlist at all."""
    d, full, prep = make_cut_dir(tmp_path)
    assert run_mk_cut(d, prep, "--full-netlist", str(full)) == 0
    row = by_site(read_tsv(d / "cut_dropped.tsv"))[("x1", pin)]
    assert row["class"] == "excluded-flop-capture" and row["net"] == "-"
