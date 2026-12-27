"""Tests for tools/dft/atpg/xgrade.py and xgrade.cpp: the grade with unknown SRAM read data.
data.

The grade tests build the C++ grader and are skipped on a host without g++.

Doc: tm:ch:dft-architecture:21-coverage-goal-decision-8-a-goal-not-a-commitment-a
"""

import itertools
import random
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "dft" / "atpg"))

# pylint: disable=import-error,wrong-import-position
import xgrade  # type: ignore[import-not-found]  # noqa: E402

needs_cxx = pytest.mark.skipif(shutil.which("g++") is None, reason="no g++")
DOUT = "u.sram_0.dout0[0]"
# y = a & dout (observed latch), z = a | b (output), w = b (tied-off latch), n = ~a (no observer)
CUT = f""".model t
.inputs a b {DOUT}
.outputs z
.latch y q re c 2
.latch cvt_lost_capture r re c 2
.names a {DOUT} y
11 1
.names a b z
00 0
.names b w
1 1
.names a n
0 1
.names cvt_lost_capture
.end
"""
SITES = ["y", "z", "w", "n"]


def run(tmp_path, cut, sites, patterns, *extra):
    """{(site, stuck): detected} of one grade."""
    (tmp_path / "c.blif").write_text(cut)
    (tmp_path / "s.txt").write_text("\n".join(sites))
    (tmp_path / "p.test").write_text(
        "* comment\n" + "".join(f"{i}: {p}\n" for i, p in enumerate(patterns))
    )
    args = ["--cut", "c.blif", "--sites", "s.txt", "--patterns", "p.test", "--out", "o.status"]
    args = [a if a.startswith("--") else str(tmp_path / a) for a in args]
    assert xgrade.main([*args, "--work-dir", str(tmp_path / "work"), *extra]) == 0
    codes = [ln.split()[1] for ln in (tmp_path / "o.status").read_text().split("\n") if ln]
    return {(s, v): codes[2 * i + v] == "D" for i, s in enumerate(sites) for v in (0, 1)}


# inputs in the order a b dout q r
EVERY = ["".join(bits) for bits in itertools.product("01", repeat=5)]


@needs_cxx
def test_unknown_read_data_blocks_the_detection(tmp_path):
    """Unknown read data blocks the detection."""
    unknown = run(tmp_path, CUT, SITES, EVERY)
    free = run(tmp_path, CUT, SITES, EVERY, "--free-read-data")
    assert free[("y", 0)] and free[("y", 1)]
    assert not unknown[("y", 0)]  # y = 1 needs a known 1 on dout
    assert unknown[("y", 1)]  # a = 0 gives a known 0, whatever dout is
    assert unknown[("z", 0)] and unknown[("z", 1)]


@needs_cxx
def test_a_tied_off_latch_and_a_net_without_observer_give_no_detection(tmp_path):
    """A tied off latch and a net without observer give no detection."""
    got = run(tmp_path, CUT, SITES, EVERY, "--free-read-data")
    assert not any(got[(s, v)] for s in ("w", "n") for v in (0, 1))


@needs_cxx
def test_detection_needs_a_pattern_that_activates_the_fault(tmp_path):
    """Detection needs a pattern that activates the fault."""
    got = run(tmp_path, CUT, SITES, ["00000"])
    assert got[("z", 1)] and not got[("z", 0)]


@needs_cxx
def test_an_incomplete_block_adds_no_pattern(tmp_path):
    """z = a | b is 1 in the only pattern, so z stuck at 1 must stay undetected."""
    got = run(tmp_path, CUT, SITES, ["11000"])
    assert got[("z", 0)] and not got[("z", 1)]


def test_the_tied_off_latch_is_not_an_observed_net():
    """The tied off latch is not an observed net."""
    assert xgrade.parse_cut(CUT).observed == ["z", "y"]


@needs_cxx
def test_a_later_block_of_patterns_still_detects(tmp_path):
    """A later block of patterns still detects."""
    got = run(tmp_path, CUT, SITES, ["00000"] * 70 + ["10000"])
    assert got[("z", 0)]


def random_cut(rng):
    """(cut text, {net: (input nets, on-set)}, gate nets) over inputs a b c and two SRAM outputs."""
    nets = ["a", "b", "c", "sram.dout[0]", "sram.dout[1]"]
    gates = {}
    for i in range(12):
        inputs = rng.sample(nets, 2)
        on = rng.sample(["00", "01", "10", "11"], rng.randint(1, 3))
        gates[f"g{i}"] = (inputs, on)
        nets.append(f"g{i}")
    text = [".inputs a b c sram.dout[0] sram.dout[1]", ".outputs g10 g11"]
    for out, (inputs, on) in gates.items():
        text += [f".names {' '.join(inputs)} {out}"] + [f"{row} 1" for row in on]
    return "\n".join(text) + "\n", gates, list(gates)


def outputs(gates, state, fault):
    """Outputs of the random cut for one input state, with one net forced to `fault`."""
    val = dict(state)
    for net, (inputs, on) in gates.items():
        val[net] = int("".join(str(val[n]) for n in inputs) in on)
        if net == fault[0]:
            val[net] = fault[1]
    return val["g10"], val["g11"]


def seen_for_every_read_data(gates, pattern, fault):
    """True if one output detects the fault with the same values for each value of the SRAM data."""
    runs = []
    for d0, d1 in itertools.product((0, 1), repeat=2):
        state = dict(zip("abc", map(int, pattern[:3])), **{"sram.dout[0]": d0, "sram.dout[1]": d1})
        runs.append((outputs(gates, state, (None, 0)), outputs(gates, state, fault)))
    return any(
        len({(g[o], f[o]) for g, f in runs}) == 1 and runs[0][0][o] != runs[0][1][o] for o in (0, 1)
    )


@needs_cxx
@pytest.mark.parametrize("seed", range(6))
def test_grade_with_unknown_data_claims_no_false_detection(tmp_path, seed):
    """Brute force over the SRAM data is the independent reference."""
    rng = random.Random(seed)
    text, gates, sites = random_cut(rng)
    pattern = "".join(rng.choice("01") for _ in range(5))
    got = run(tmp_path, text, sites, [pattern])
    for fault, detected in got.items():
        assert not detected or seen_for_every_read_data(gates, pattern, fault), fault
    free = run(tmp_path, text, sites, [pattern], "--free-read-data")
    state = dict(zip(["a", "b", "c", "sram.dout[0]", "sram.dout[1]"], map(int, pattern)))
    for fault, detected in free.items():
        assert detected == (outputs(gates, state, fault) != outputs(gates, state, (None, 0))), fault


@pytest.mark.parametrize(
    "cut, sites, unknown, message",
    [
        (CUT, ["nosuch"], None, "not nets of the cut"),
        (CUT, ["y"], "no_such_input", "matches"),
        (".inputs a\n.names a x y\n11 1\n.names y x\n1 1\n", ["y"], None, "loop"),
        (".inputs a\n.names a x y\n11 1\n", ["y"], None, "no driver"),
    ],
)
def test_wrong_input_is_an_error(cut, sites, unknown, message):
    """Wrong input is an error."""
    with pytest.raises(SystemExit, match=message):
        xgrade.net_text(xgrade.parse_cut(cut), sites, unknown)


@needs_cxx
@pytest.mark.parametrize("pattern", ["0000", "0000x"])
def test_wrong_pattern_fails_the_grade(tmp_path, pattern):
    """Wrong pattern fails the grade."""
    (tmp_path / "c.blif").write_text(CUT)
    (tmp_path / "s.txt").write_text("y")
    (tmp_path / "p.test").write_text(f"1: {pattern}\n")
    args = [
        f"--cut={tmp_path / 'c.blif'}",
        f"--sites={tmp_path / 's.txt'}",
        f"--patterns={tmp_path / 'p.test'}",
    ]
    assert xgrade.main([*args, f"--out={tmp_path / 'o'}"]) == 1
    assert not (tmp_path / "o").exists()
