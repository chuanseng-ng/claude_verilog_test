"""The cut evaluator and the shift model of tools/dft/atpg/capture_proof.py.

Doc: tm:pd:sky130-soc-plugin-librelane-cvt-tcl-scan-insert
"""

import random
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "dft" / "atpg"))

import capture_proof  # type: ignore[import-not-found]  # noqa: E402

BLIF = """.model m
.inputs a b
.latch d q re clk 2
.names a b d
11 1
.names a q n
00 0
.end
"""


def test_cut_evaluates_on_set_and_off_set_covers(tmp_path):
    """An on-set cover gives the AND; a cover of zeros gives the complement of its cube."""
    path = tmp_path / "m.blif"
    path.write_text(BLIF)
    cut = capture_proof.Cut(str(path))
    assert cut.latches == [("d", "q")]
    a, b, q = 0b0101, 0b0011, 0b0110
    assert cut.values(["d", "n"], {"a": a, "b": b, "q": q}, 0b1111) == [a & b, (a | q) & 0b1111]


def test_cut_refuses_a_net_with_no_value(tmp_path):
    """A missing input is an error, not a zero."""
    path = tmp_path / "m.blif"
    path.write_text(BLIF)
    with pytest.raises(SystemExit, match="no driver"):
        capture_proof.Cut(str(path)).values(["d"], {"a": 1}, 1)


def test_falling_head_takes_data_on_the_last_edge():
    """A falling flop at the chain head follows the port; the state before that edge differs."""
    flops = {"f": True, "r": True}
    chains = capture_proof.Chains(
        sce=flops,
        falling={"f": True, "r": False},
        scd={"f": ("port", "scan_in_i[0]", 0), "r": ("flop", "f", 0)},
    )
    before, after = chains.load(cycles=8, patterns=64, rng=random.Random(1))
    head, tail = chains.index["f"], chains.index["r"]
    assert not np.array_equal(before[head], after[head])
    assert np.array_equal(before[tail], after[tail])
    # the rising flop took the head value of the edge before the last falling edge
    assert np.array_equal(after[tail], before[head])
    stream = chains.unload(after, {0: ("flop", "r", 0)}, cycles=2)[0]
    assert np.array_equal(stream[0], after[tail])
    assert np.array_equal(stream[1], after[head])


def test_tied_flops_checks_the_count(tmp_path):
    """The tie-1 flops must be as many as the manifest of netlist_prep says."""
    manifest = tmp_path / "x.json"
    manifest.write_text('{"tied_one_flops": 1}')

    class Gate:
        flop_pins = {"i": {"Q": "u.scan_s1_q"}, "j": {"Q": "other"}}

    assert capture_proof.tied_flops(str(manifest), r"scan_s1_q$", Gate()) == {"u.scan_s1_q": 1}
    with pytest.raises(SystemExit, match="ties 1"):
        capture_proof.tied_flops(str(manifest), r"nothing", Gate())
