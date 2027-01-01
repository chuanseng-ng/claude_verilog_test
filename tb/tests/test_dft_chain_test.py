"""Tests for tools/dft/atpg/chain_test.py, on a toy netlist: chain tracing and patterns.

The toy has two chains.  Chain 0 has a hold buffer, an inverter and a gated scan output.  Chain 1
passes a splice mux.  The gate of chain 0 opens after three clock pulses.

Doc: tm:ch:dft-architecture:chain-test
"""

import re
import sys
from pathlib import Path

import pytest

ATPG_DIR = Path(__file__).resolve().parents[2] / "tools" / "dft" / "atpg"
sys.path.insert(0, str(ATPG_DIR))

import chain_excite as ce  # type: ignore[import-not-found]  # noqa: E402
import chain_test as ct  # type: ignore[import-not-found]  # noqa: E402

FF = (
    " sky130_fd_sc_hd__sdfxtp_1 {name} (.CLK(clk_i),\n    .D({d}),\n    .SCD({scd}),\n"
    "    .SCE(scan_en_i),\n    .Q({q}));\n"
)
GFF = " sky130_fd_sc_hd__dfxtp_1 {name} (.CLK(clk_i), .D({d}), .Q({q}));\n"

NETLIST = (
    "module top (clk_i, rst_n_i, scan_en_i, scan_mode_i, d_i, scan_in_i, scan_out_o);\n"
    " input clk_i;\n input rst_n_i;\n input scan_en_i;\n input scan_mode_i;\n input d_i;\n"
    " input [1:0] scan_in_i;\n output [1:0] scan_out_o;\n"
    + GFF.format(name="g1", d="scan_mode_i", q="g1q")
    + GFF.format(name="g2", d="g1q", q="g2q")
    + GFF.format(name="g3", d="g2q", q="gate")
    + FF.format(name="a", d="d_i", scd="scan_in_i[0]", q="qa")
    + " sky130_fd_sc_hd__dlygate4sd3_1 hold0 (.A(qa), .X(qa_d));\n"
    + FF.format(name="b", d="qa", scd="qa_d", q="qb")
    + " sky130_fd_sc_hd__inv_2 inv0 (.A(qb), .Y(qb_n));\n"
    + FF.format(name="c", d="qa", scd="qb_n", q="qc")
    + " sky130_fd_sc_hd__and2_1 gate0 (.A(qc), .B(gate), .X(scan_out_o[0]));\n"
    + FF.format(name="e", d="d_i", scd="scan_in_i[1]", q="qe")
    + " sky130_fd_sc_hd__buf_1 sel (.A(scan_mode_i), .X(mode_buf));\n"
    + " sky130_fd_sc_hd__mux2_1 splice (.A0(d_i), .A1(qe), .S(mode_buf), .X(spliced));\n"
    + FF.format(name="f", d="d_i", scd="spliced", q="qf")
    + " assign scan_out_o[1] = qf;\n"
    + "endmodule\n"
)

PROTOCOL = ct.Protocol(
    clock="clk_i",
    reset="rst_n_i",
    scan_en="scan_en_i",
    consts={"scan_mode_i": 1},
    entry_pulses=3,
    spare_pulses=1,
)


def load(text=NETLIST):
    """Load."""
    return ct.parse_netlist(text.splitlines(keepends=True))


def patterns(flush=8, random_bits=24, protocol=PROTOCOL):
    """Patterns."""
    net = load()
    return ct.build_patterns(
        net, ct.trace_chains(net, protocol.consts), protocol, flush, random_bits, seed=1
    )


def simulate(pat, text=NETLIST, stuck=None, init=0):
    """Scan-out bits of each cycle, before the clock pulse.

    Flops start at `init`.  `stuck` is a (flop, value) pair."""
    net = load(text)
    state = {i: init for i, c in net.cells.items() if ct.is_flop(c.typ)}
    seen = []
    for cyc in pat.cycles:
        vals = {name: int(cyc.inputs[k]) for k, name in enumerate(pat.inputs)}
        for inst, q in state.items():
            vals[net.cells[inst].pins["Q"]] = stuck[1] if stuck and stuck[0] == inst else q
        for _ in range(8):
            for dst, src in net.assigns:
                if src in vals:
                    vals[dst] = vals[src]
            for c in net.cells.values():
                if ct.is_flop(c.typ):
                    continue
                out = ct.cell_value(c.typ, c.pins, vals.get)
                if out is not None:
                    vals[c.pins["Y" if "Y" in c.pins else "X"]] = out
        seen.append("".join(str(vals.get(n, 0)) for n in pat.outputs))
        if cyc.pulse:
            state = {
                i: vals[net.cells[i].pins["SCD" if vals.get(net.cells[i].pins.get("SCE")) else "D"]]
                for i in state
            }
    return seen


def mismatches(pat, seen):
    """Mismatches."""
    compared = bad = 0
    for cyc, got in zip(pat.cycles, seen):
        for exp, mask, have in zip(cyc.expected, cyc.mask, got):
            if mask == "1":
                compared += 1
                bad += exp != have
    return compared, bad


def test_chain_lengths_and_inversions_come_from_the_netlist():
    """Chain lengths and inversions come from the netlist."""
    net = load()
    chains = ct.trace_chains(net, PROTOCOL.consts)
    assert [c.flops for c in chains] == [["a", "b", "c"], ["e", "f"]]
    assert [c.inverted for c in chains] == [True, False]


def test_an_inverting_gate_of_the_scan_output_inverts_the_chain():
    """An inverting gate of the scan output inverts the chain."""
    text = NETLIST.replace(
        "sky130_fd_sc_hd__and2_1 gate0 (.A(qc), .B(gate), .X(",
        "sky130_fd_sc_hd__nand2_1 gate0 (.A(qc), .B(gate), .Y(",
    )
    assert [c.inverted for c in ct.trace_chains(load(text), PROTOCOL.consts)] == [False, False]
    pat = ct.build_patterns(
        load(text), ct.trace_chains(load(text), PROTOCOL.consts), PROTOCOL, 8, 24, seed=1
    )
    assert mismatches(pat, simulate(pat, text=text))[1] == 0


def test_an_exclusive_or_on_the_scan_output_is_refused():
    """An exclusive or on the scan output is refused."""
    text = NETLIST.replace("sky130_fd_sc_hd__and2_1 gate0", "sky130_fd_sc_hd__xor2_1 gate0")
    with pytest.raises(SystemExit, match="does not lead to c"):
        ct.trace_chains(load(text), PROTOCOL.consts)


def test_a_mux_without_a_constant_select_is_refused():
    """A mux without a constant select is refused."""
    net = load()
    with pytest.raises(SystemExit, match="f: SCD"):
        ct.trace_chains(net, {})


def test_a_flop_on_no_chain_is_refused():
    """A flop on no chain is refused."""
    text = NETLIST.replace(
        "endmodule", FF.format(name="lost", d="d_i", scd="qa", q="qx") + "endmodule"
    )
    with pytest.raises(SystemExit, match="a: Q feeds"):
        ct.trace_chains(load(text), PROTOCOL.consts)


def test_the_good_machine_matches_and_compares_bits():
    """The good machine matches and compares bits."""
    pat = patterns()
    compared, bad = mismatches(pat, simulate(pat))
    assert bad == 0
    # each chain is compared from the arrival of its first bit to the end of the stream and tail
    assert compared == 2 * (8 + 24 + 3) - 3 - 2


def test_negative_control_a_broken_stage_fails():
    """Negative control a broken stage fails."""
    pat = patterns()
    assert mismatches(pat, simulate(pat, stuck=("b", 0)))[1] > 0


def test_negative_control_a_wrong_chain_length_fails():
    """Negative control a wrong chain length fails."""
    pat = patterns()
    shorter = NETLIST.replace(".SCD(qb_n)", ".SCD(qa_d)")
    assert mismatches(pat, simulate(pat, text=shorter))[1] > 0


def test_protocol_cycles():
    """Protocol cycles."""
    pat = patterns()
    column = {n: k for k, n in enumerate(pat.inputs)}
    en = [c.inputs[column["scan_en_i"]] for c in pat.cycles]
    rst = [c.inputs[column["rst_n_i"]] for c in pat.cycles]
    pulses = [c.pulse for c in pat.cycles]
    # the scan enable changes only in a cycle without a pulse
    assert all(not pulses[k] for k in range(1, len(en)) if en[k] != en[k - 1])
    # three entry pulses, one spare pulse and one reset pulse, all with the scan enable low
    first = en.index("1")
    assert sum(pulses[:first]) == 5
    assert [rst[k] for k in range(first) if pulses[k]] == ["1", "1", "1", "1", "0"]
    assert sum(pulses[first:]) == 8 + 24 + 3
    # no output is compared before the shift
    assert all(set(c.mask) == {"0"} for c in pat.cycles[:first])


def test_pattern_file_round_trip(tmp_path):
    """Pattern file round trip."""
    pat = patterns()
    path = tmp_path / "toy.chain"
    ct.write_pattern(pat, path)
    back = ct.read_pattern(path)
    assert (back.inputs, back.outputs, back.cycles) == (pat.inputs, pat.outputs, pat.cycles)
    assert back.header["chains"] == [
        {"index": 0, "length": 3, "inverted": True},
        {"index": 1, "length": 2, "inverted": False},
    ]
    assert back.header["pulses"] == 5 + 8 + 24 + 3


def test_stimulus_and_compare_use_the_same_strobe_steps():
    """Stimulus and compare use the same strobe steps."""
    pat = patterns(flush=4, random_bits=0)
    lines, strobed = ct.to_stim(pat, every_bit=False)
    assert [k for k, line in enumerate(lines) if line.startswith("1")] == [
        step for step, _ in strobed
    ]
    good = ["scan_out_o[0] scan_out_o[1] \n"] + [
        f"{step} {pat.cycles[cyc].expected}\n" for step, cyc in strobed
    ]
    compared, bad = ct.compare(pat, good)
    assert compared > 0 and bad == 0
    flipped = [good[0]] + [
        line.split()[0] + " " + line.split()[1].translate(str.maketrans("01", "10")) + "\n"
        for line in good[1:]
    ]
    assert ct.compare(pat, flipped) == (compared, compared)
    # an unknown value at a compared position is a mismatch
    unknown = [good[0]] + [line.split()[0] + " xx\n" for line in good[1:]]
    assert ct.compare(pat, unknown) == (compared, compared)
    # the grading stimulus strobes only cycles in which every bit is compared
    assert all(set(pat.cycles[c].mask) == {"1"} for _, c in ct.to_stim(pat, every_bit=True)[1])


def test_compare_refuses_an_empty_trace():
    """Compare refuses an empty trace."""
    with pytest.raises(SystemExit, match="no compared bit"):
        ct.compare(patterns(), ["scan_out_o[0] scan_out_o[1] \n"])


def test_model_outputs_are_cut_to_the_scan_outputs():
    """Model outputs are cut to the scan outputs."""
    model = "n 5 0 1\ng 0 2 1 3\no scan_out_o[0] 2\no y_o 3\no scan_out_o[1] 4\n"
    assert (
        ct.keep_outputs(model, ["scan_out_o[0]", "scan_out_o[1]"])
        == "n 5 0 1\ng 0 2 1 3\no scan_out_o[0] 2\no scan_out_o[1] 4\n"
    )


def _cell(name, inputs, out, function):
    pins = "".join(f'pin ("{p}") {{ direction : "input"; }} ' for p in inputs)
    return (
        f'cell ("sky130_fd_sc_hd__{name}") {{ {pins}'
        f'pin ("{out}") {{ direction : "output"; function : "{function}"; }} }}\n'
    )


LIBERTY = (
    "library (toy) {\n"
    + _cell("dlygate4sd3_1", ["A"], "X", "A")
    + _cell("buf_1", ["A"], "X", "A")
    + _cell("inv_2", ["A"], "Y", "!A")
    + _cell("and2_1", ["A", "B"], "X", "(A&B)")
    + _cell("mux2_1", ["A0", "A1", "S"], "X", "(A0&!S) | (A1&S)")
    + _cell("xor2_1", ["A", "B"], "X", "(A&!B) | (!A&B)")
    + "}\n"
)

# b holds its value, c captures its own scan data, f captures a value that is never known
HOLD = (
    NETLIST.replace(".D(qa),\n    .SCD(qa_d)", ".D(qb),\n    .SCD(qa_d)")
    .replace(".D(qa),\n    .SCD(qb_n)", ".D(qb_n),\n    .SCD(qb_n)")
    .replace(".D(d_i),\n    .SCD(spliced)", ".D(gate),\n    .SCD(spliced)")
)


def proof(tmp_path, text=HOLD, random_bits=24, flush=8):
    """Proof of the toy netlist."""
    (tmp_path / "toy.lib").write_text(LIBERTY, encoding="utf-8")
    net = load(text)
    chains = ct.trace_chains(net, PROTOCOL.consts)
    pat = ct.build_patterns(net, chains, PROTOCOL, flush, random_bits, seed=1)
    return pat, ce.prove(net, chains, PROTOCOL, pat, tmp_path / "toy.lib")


def faulty_detected(pat, flop, data_net, init):
    """Brute force: flop `flop` with its scan enable stuck at 0 takes `data_net` on each pulse."""
    head = f"sdfxtp_1 {flop} ("
    before, after = HOLD.split(head)
    body, rest = after.split(";", 1)
    body = re.sub(r"\.SCD\([^)]*\)", f".SCD({data_net})", body)
    return mismatches(pat, simulate(pat, text=before + head + body + ";" + rest, init=init))[1] > 0


def test_a_scan_enable_stuck_at_0_is_proven_where_data_and_scan_data_differ(tmp_path):
    """A scan enable stuck at 0 is proven where data and scan data differ."""
    pat, got = proof(tmp_path)
    assert {f: v["sce0"] for f, v in got.flops.items()} == {
        "a": True,
        "b": True,
        "c": False,
        "e": True,
        "f": False,
    }
    for flop, data in (("a", "d_i"), ("b", "qb"), ("e", "d_i")):
        for init in (0, 1):
            assert faulty_detected(pat, flop, data, init)
    for init in (0, 1):
        assert not faulty_detected(pat, "c", "qb_n", init)


def test_both_scan_data_faults_need_both_values_in_the_compared_window(tmp_path):
    """Both scan data faults need both values in the compared window."""
    _, got = proof(tmp_path)
    assert all(v["scd0"] and v["scd1"] for v in got.flops.values())
    _, short = proof(tmp_path, flush=2, random_bits=0)
    assert not all(v["scd0"] and v["scd1"] for v in short.flops.values())


def test_the_proof_model_reproduces_the_expected_scan_out(tmp_path):
    """The proof model reproduces the expected scan out."""
    _, got = proof(tmp_path, text=NETLIST.replace(".B(gate)", ".B(mode_buf)"))
    assert got.mismatches == 0
    assert got.compared == 24 + 8 + 3 - 3 + 24 + 8 + 3 - 2


def test_an_unknown_data_value_proves_nothing(tmp_path):
    """An unknown data value proves nothing."""
    text = HOLD.replace(".D(d_i),\n    .SCD(scan_in_i[0])", ".D(gate),\n    .SCD(scan_in_i[0])")
    assert not proof(tmp_path, text=text)[1].flops["a"]["sce0"]


def test_the_proof_gives_the_shift_length_that_each_flop_needs(tmp_path):
    """The proof gives the shift length that each flop needs."""
    _, got = proof(tmp_path)
    assert got.flops["f"]["pulses"] is None
    need = got.flops["b"]["pulses"]
    assert 0 < need <= 24 + 8 + 3
    _, short = proof(tmp_path, random_bits=need - 8 - 3)
    assert short.flops["b"]["sce0"]


def test_the_clock_edge_is_traced_through_gates_and_a_clock_gate():
    """The clock edge is traced through gates and a clock gate."""
    net = load(
        "module top (clk_i, en_i, tck_i);\n input clk_i;\n input en_i;\n input tck_i;\n"
        " sky130_fd_sc_hd__a22o_1 sw (.A1(tck_i), .A2(en_i), .B1(clk_i), .B2(en_i), .X(sw_clk));\n"
        " sky130_fd_sc_hd__dlclkp_1 cg (.CLK(sw_clk), .GATE(en_i), .GCLK(gclk));\n"
        " sky130_fd_sc_hd__clkinv_2 inv0 (.A(gclk), .Y(gclk_n));\n"
        " sky130_fd_sc_hd__xor2_1 odd (.A(clk_i), .B(en_i), .X(odd_clk));\n"
        "endmodule\n"
    )
    assert ce.clock_sense(net, "gclk", "clk_i") is False
    assert ce.clock_sense(net, "gclk_n", "clk_i") is True
    assert ce.clock_sense(net, "odd_clk", "clk_i") is None
    assert ce.clock_sense(net, "en_i", "clk_i") is None
