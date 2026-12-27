"""Tests for tools/dft/atpg/falling_capture.py: the falling-edge cut and the joined status.
joined status.

Doc: tm:ch:dft-architecture:21-coverage-goal-decision-8-a-goal-not-a-commitment-a
"""

import itertools
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "dft" / "atpg"))

# pylint: disable=import-error,wrong-import-position
import falling_capture  # type: ignore[import-not-found]  # noqa: E402
import xgrade  # type: ignore[import-not-found]  # noqa: E402

# chain f0 (falling), f1 (falling), f2 (rising).  Latch order f0, f1, f2.
CUT = """.model t
.inputs a clk_i
.outputs y
.latch d0 q0 fe clk_i 2
.latch d1 q1 fe clk_i 2
.latch d2 q2 re clk_i 2
.names q0 q1 n0
10 1
.names n0 a d0
11 1
.names q1 d1
1 1
.names q0 d2
1 1
.names q0 y
1 1
.end
"""
INSTS = ["f0", "f1", "f2"]
ALIAS = {"f0": "f1", "f1": "f2"}


def netlist(falling):
    """Three scan flops; the ones in `falling` take the falling-edge cell."""
    cells = [
        f" sky130_fd_sc_hd__sdfrtn_1 {f} (.CLK_N(clk_i), .Q(q{f[1]}));"
        if f in falling
        else f" sky130_fd_sc_hd__sdfxtp_1 {f} (.CLK(clk_i), .Q(q{f[1]}));"
        for f in INSTS
    ]
    return "module t (clk_i);\n" + "\n".join(cells) + "\nendmodule\n"


def values(text, state):
    """Every net of a cut for the given values of its inputs."""
    cut = xgrade.parse_cut(text)
    val = dict(state)
    for net in xgrade.topological(cut):
        inputs, rows = cut.gates[net]
        hit = any(all(c in ("-", str(val[n])) for c, n in zip(r[0], inputs)) for r in rows)
        val[net] = int(hit == (not rows or rows[0][-1] == "1"))
    return val


def make_cut():
    """The falling cut of CUT."""
    return falling_capture.falling_cut(CUT, INSTS, ALIAS, ["clk_i"])[0]


def test_falling_flop_reads_the_loaded_bit_of_the_flop_behind_it():
    """A falling-edge Q reads the loaded bit one position further, not a chain of aliases."""
    text = make_cut()
    for a, q0, q1, q2 in itertools.product((0, 1), repeat=4):
        val = values(text, {"a": a, "clk_i": 0, "q0": q0, "q1": q1, "q2": q2})
        assert val["d0"] == (q1 & (1 - q2) & a)
        assert val["d1"] == q2


def test_latch_d_that_is_the_q_of_a_falling_flop_reads_the_previous_state():
    """Latch d that is the q of a falling flop reads the previous state."""
    text = CUT.replace(".latch d1 q1", ".latch q0 q1")
    new = falling_capture.falling_cut(text, INSTS, ALIAS, ["clk_i"])[0]
    d1 = [ln.split()[1] for ln in new.split("\n") if ln.startswith(".latch")][1]
    assert values(new, {"a": 0, "clk_i": 0, "q0": 0, "q1": 1, "q2": 0})[d1] == 1


def test_only_the_falling_flops_are_observed():
    """Only the falling flops are observed."""
    cut = xgrade.parse_cut(make_cut())
    assert cut.observed == ["d0", "d1"]
    latches = [ln.split() for ln in make_cut().split("\n") if ln.startswith(".latch")]
    assert [t[1] for t in latches] == ["d0", "d1", "cvt_lost_capture"]
    assert [t[2] for t in latches] == ["q0", "q1", "q2"]  # the pattern bit order does not change
    assert ".outputs\n" in make_cut()


@pytest.mark.parametrize("chain", [["f2", "f0", "f1"], ["f0", "f2", "f1"]])
def test_falling_flops_that_are_not_at_the_chain_head_are_an_error(chain):
    """Falling flops that are not at the chain head are an error."""
    with pytest.raises(SystemExit, match="not at the chain head"):
        falling_capture.head_aliases([chain], {"f0", "f1"})


def test_chain_without_rising_flop_or_without_falling_flop_is_an_error():
    """Chain without rising flop or without falling flop is an error."""
    with pytest.raises(SystemExit, match="no rising-edge flop"):
        falling_capture.head_aliases([["f0", "f1"]], {"f0", "f1"})
    with pytest.raises(SystemExit, match="observes nothing"):
        falling_capture.head_aliases([["f0", "f1"]], set())


def test_capture_that_depends_on_the_clock_is_an_error():
    """Capture that depends on the clock is an error."""
    text = CUT.replace(".names n0 a d0\n11 1", ".names n0 clk_i d0\n11 1")
    with pytest.raises(SystemExit, match="depends on the clock"):
        falling_capture.falling_cut(text, INSTS, ALIAS, ["clk_i"])


@pytest.mark.parametrize(
    "text, insts, message",
    [
        (CUT, INSTS[:2], "latches"),
        (CUT, ["f0", "f1", "other"], "not latches of the cut"),
        (CUT.replace(".end", ".names a q0\n1 1\n.end"), INSTS, "driven by a gate"),
    ],
)
def test_cut_that_does_not_fit_the_map_is_an_error(text, insts, message):
    """Cut that does not fit the map is an error."""
    with pytest.raises(SystemExit, match=message):
        falling_capture.falling_cut(text, insts, ALIAS, ["clk_i"])


def run_cut(tmp_path, plan, falling=("f0", "f1")):
    """Run the cut command on CUT with the given map.json content."""
    (tmp_path / "cut.blif").write_text(CUT)
    (tmp_path / "net.v").write_text(netlist(falling))
    (tmp_path / "map.json").write_text(json.dumps(plan))
    args = [f"--{k}={tmp_path / v}" for k, v in (("cut", "cut.blif"), ("netlist", "net.v"))]
    args += [f"--map={tmp_path / 'map.json'}", f"--out={tmp_path / 'fall.blif'}"]
    return falling_capture.main(["cut", *args])


def test_cut_command_finds_the_falling_flops_in_the_netlist(tmp_path):
    """Cut command finds the falling flops in the netlist."""
    plan = {"chains": [INSTS], "latches": [{"inst": f} for f in INSTS]}
    assert run_cut(tmp_path, plan) == 0
    assert (tmp_path / "fall.blif").read_text() == make_cut()
    with pytest.raises(SystemExit, match="not at the chain head"):
        run_cut(tmp_path, plan, falling=("f1",))


@pytest.mark.parametrize(
    "plan, message",
    [
        ({"chains": [INSTS]}, "no chains or latches"),
        ({"chains": [["f9"]], "latches": []}, "are not in"),
    ],
)
def test_cut_command_rejects_a_wrong_map(tmp_path, plan, message):
    """Cut command rejects a wrong map."""
    with pytest.raises(SystemExit, match=message):
        run_cut(tmp_path, plan)


# 0: normal only, 1: falling only, 2: both, 3: none (U), 4: none (R), 5: unconfirmed ATPG D
ATPG = ["D", "U", "D", "U", "R", "D"]
NORMAL = ["D", "N", "D", "N", "N", "N"]
FALLING = [["N", "D", "N", "N", "N", "N"], ["N", "N", "D", "N", "N", "N"]]


def test_join_counts_a_detection_of_either_procedure():
    """Join counts a detection of either procedure."""
    codes, info = falling_capture.join(ATPG, [NORMAL], FALLING)
    assert codes == ["D", "D", "D", "U", "R", "N"]
    assert info == {"faults": 6, "detected": 3, "normal": 2, "falling_only": 1}
    assert falling_capture.join(ATPG, [NORMAL], [])[0] == ["D", "U", "D", "U", "R", "N"]


@pytest.mark.parametrize("where", ["atpg", "normal", "falling"])
def test_join_of_status_lists_of_different_length_is_an_error(where):
    """Join of status lists of different length is an error."""
    cut = {"atpg": ATPG, "normal": NORMAL, "falling": FALLING[0]}
    cut[where] = cut[where][:-1]
    with pytest.raises(SystemExit, match="different length"):
        falling_capture.join(cut["atpg"], [cut["normal"]], [cut["falling"]])


@pytest.mark.parametrize("text", ["0 D\n2 D\n", "0 D\n0 U\n", "0 X\n", "0\n", ""])
def test_bad_status_file_is_an_error(tmp_path, text):
    """Bad status file is an error."""
    (tmp_path / "s").write_text(text)
    with pytest.raises(SystemExit):
        falling_capture.read_status(str(tmp_path / "s"))


def test_join_command_writes_a_status_file(tmp_path):
    """Join command writes a status file."""
    for name, codes in (("a", ATPG), ("n", NORMAL), ("f", FALLING[0])):
        (tmp_path / name).write_text("".join(f"{k} {c}\n" for k, c in enumerate(codes)))
    args = [
        f"--atpg={tmp_path / 'a'}",
        "--normal",
        str(tmp_path / "n"),
        "--falling",
        str(tmp_path / "f"),
    ]
    assert falling_capture.main(["join", *args, f"--out={tmp_path / 'out'}"]) == 0
    assert falling_capture.read_status(str(tmp_path / "out")) == ["D", "D", "D", "U", "R", "N"]
