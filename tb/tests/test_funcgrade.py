"""Verdicts of the functional fault grader on a netlist small enough to check."""

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

TOOLS = Path(__file__).resolve().parents[2] / "tools" / "dft" / "funcgrade"


def load(name: str) -> ModuleType:
    """Import a script of tools/dft/funcgrade as a module."""
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


grade = load("grade")
model = load("model")

LIBERTY = """
library (t) {
  cell ("sky130_t__and2") {
    pin ("A") { direction : "input"; }
    pin ("B") { direction : "input"; }
    pin ("X") { direction : "output"; function : "(A&B)"; }
  }
  cell ("sky130_t__dfxtp") {
    ff ("IQ","IQ_N") { clocked_on : "CLK"; next_state : "D"; }
    pin ("CLK") { direction : "input"; }
    pin ("D") { direction : "input"; }
    pin ("Q") { direction : "output"; function : "IQ"; }
  }
}
"""

# y is a registered a&b; u is never clocked (unknown); dead drives no port; r is a small SRAM.
NETLIST = """module soc_top (a, b, clk, en, web, y, u, r);
 input a;
 input b;
 input clk;
 input en;
 input web;
 output y;
 output u;
 output [1:0] r;
 wire ab;
 wire dead;
 wire low;
 sky130_t__and2 g_and (.A(a), .B(b), .X(ab));
 sky130_t__dfxtp f_y (.CLK(clk), .D(ab), .Q(y));
 sky130_t__dfxtp f_u (.CLK(low), .D(ab), .Q(u));
 sky130_t__and2 g_low (.A(en), .B(low_n), .X(low));
 sky130_t__and2 g_dead (.A(a), .B(b), .X(dead));
 sky130_sram_t_1rw1r_2x4_8 m (.clk0(clk), .csb0(en), .web0(web),
    .wmask0({en_n, en_n, en_n, en_n}), .addr0({low_n, low_n}), .din0({b, a}),
    .dout0({r[1], r[0]}), .clk1(clk), .csb1(a), .addr1({low_n, low_n}));
endmodule
"""

FAULTS = [
    ("g_and", "X", 0, True),  # stem at the gate output
    ("g_and", "B", 1, True),  # branch at one input pin
    ("f_y", "Q", 1, True),  # positive control: a stuck output
    ("g_dead", "X", 1, False),  # negative control: drives no port
    ("f_y", "CLK", 0, False),  # the faulty flop keeps X, which is not a hard detection
    ("f_u", "D", 1, False),  # the good value is never known
]


def stimulus() -> str:
    """Write and read the SRAM, and clock f_y with a&b = 1 and 0."""
    lines = ["0 clk 0 en 0 web 0 a 1 b 1 en_n 1 low_n 0"]
    for a, b, web in ((1, 1, 0), (1, 1, 1), (1, 0, 0), (1, 0, 1), (0, 1, 0), (0, 1, 1)):
        lines += [f"0 a {a} b {b} web {web}", "0 clk 1", "0 clk 0", "1"]
    return "\n".join(lines) + "\n"


@pytest.mark.skipif(shutil.which("g++") is None, reason="needs g++")
def test_verdicts(tmp_path: Path) -> None:
    """The simulator detects exactly the faults of FAULTS that are marked so, and unknown values never count."""
    netlist = NETLIST.replace(" input web;\n", " input web;\n input en_n;\n input low_n;\n")
    netlist = netlist.replace("web, y", "web, en_n, low_n, y")
    (tmp_path / "n.v").write_text(netlist)
    (tmp_path / "t.lib").write_text(LIBERTY)
    faults = [{"inst": i, "pin": p, "stuck": s} for i, p, s, _ in FAULTS]
    built = model.build(tmp_path / "n.v", tmp_path / "t.lib", faults, tmp_path / "m")
    assert built.found == set(range(len(faults)))
    exe = tmp_path / "fsim"
    subprocess.run(
        [
            "g++",
            "-O1",
            "-std=c++17",
            "-w",
            f"-I{tmp_path / 'm'}",
            str(TOOLS / "fsim.cpp"),
            "-o",
            str(exe),
        ],
        check=True,
    )
    (tmp_path / "stim").write_text(stimulus())
    (tmp_path / "ids").write_text("\n".join(map(str, range(len(faults)))))
    args = [
        str(exe),
        str(tmp_path / "m" / "model.txt"),
        str(tmp_path / "stim"),
        str(tmp_path / "ids"),
    ]
    subprocess.run(args + [str(tmp_path / "res")], check=True)

    graded, hits, _ = grade.detected([tmp_path / "res"])
    assert graded == set(range(len(faults)))
    assert hits == {k for k, f in enumerate(FAULTS) if f[3]}
    good = [x.split()[1] for x in (tmp_path / "res.good").read_text().splitlines()[1:]]
    # columns: y u r[0] r[1]; the SRAM returns what was written, u stays unknown
    assert [g[0] for g in good] == ["1", "1", "0", "0", "0", "0"]
    assert {g[1] for g in good} == {"x"}
    assert [good[1][2:], good[3][2:], good[5][2:]] == ["11", "10", "01"]


def test_grade_report(tmp_path: Path) -> None:
    """A fault counts once over several result files, and the sample is repeatable."""
    faults = [{"group": "a"}, {"group": "a"}, {"group": "b"}, {"group": "b"}]
    (tmp_path / "r1").write_text("0 5 y\n1 -1 -\n2 -1 -\n")
    (tmp_path / "r2").write_text("1 9 y\n")
    text = grade.report(faults, [tmp_path / "r1", tmp_path / "r2"], base=90.0, total=100)
    assert "coverage, proven detections only: 92.000 % (+2)" in text
    assert "projected over the groups: 92.000 %" in text
    low, high = grade.wilson(75, 150)
    assert 0.41 < low < 0.43 and 0.57 < high < 0.59
    assert grade.sample(faults, 1) == grade.sample(faults, 1)
    json.dumps(faults)
