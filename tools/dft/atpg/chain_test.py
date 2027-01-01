#!/usr/bin/env python3
"""Scan chain-test patterns from a flat gate netlist, and their use as a fault-simulator stimulus.

usage: chain_test.py gen --netlist FLAT.v --preset macro|soc --out p.chain
                         [--flush N] [--random N] [--seed N]
       chain_test.py stim --pattern p.chain --good good.stim --grade grade.stim
                          [--model model.txt]
       chain_test.py check --pattern p.chain --good-trace RESULT.good

The chains, their lengths and their inversions come from the netlist.  The pattern file is plain
text: one JSON header line, then one line for each tester cycle, `pulse inputs expected mask`.  In a
cycle the tester drives the inputs with the clock low, compares the outputs that have a 1 in the
mask, and then pulses the clock if `pulse` is 1.

Doc: tm:ch:dft-architecture:chain-test
"""

import argparse
import json
import math
import random
import re
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from netlist_lib import (  # noqa: E402
    BUF_RE,
    FILLER_RE,
    FLOP_TYPE_RE,
    INV_RE,
    PIN_RE,
    SCAN_FLOP_RE,
    Cell,
    norm,
)

FORMAT = "chaintest-1"
OUT_PINS = ("X", "Y", "Q", "Q_N", "HI", "LO")
LATCH_RE = re.compile(r"sky130_fd_sc_hd__(dl|sdlclkp)")
MUX2_RE = re.compile(r"sky130_fd_sc_hd__mux2_\d+$")
INST_RE = re.compile(r"^(sky130_\w+|rv32i_cpu_top)\s+(\\\S+|[\w$]+)\s*\((.*)\)\s*;$", re.S)
DECL_RE = re.compile(r"^(input|output)\s+(?:\[(\d+):(\d+)\]\s*)?(.+);$", re.S)
SIMPLE_RE = re.compile(r"(and|nand|or|nor)\d(b*)$")
COMPOUND_RE = re.compile(r"([ao])(\d+)b*[oa](i?)$")


@dataclass
class Netlist:
    """Ports, cells and assign statements of one flat module."""

    inputs: list[str]
    outputs: list[str]
    cells: dict[str, Cell]
    assigns: list[tuple[str, str]]


class Chain(NamedTuple):
    """One traced scan chain."""

    flops: list[str]  # from scan-in to scan-out
    inverted: bool


@dataclass(frozen=True)
class Protocol:
    """Pins and pulses of scan entry and shift."""

    clock: str
    reset: str  # active low
    scan_en: str
    consts: dict[str, int]  # pins that the tester holds for the whole shift
    entry_pulses: int  # pulses with the scan enable low after scan entry
    spare_pulses: int


PRESETS = {
    "macro": Protocol("clk_i", "rst_n_i", "scan_en_i", {"scan_mode_i": 1}, 0, 0),
    "soc": Protocol(
        "scan_clk_i", "scan_rst_ni", "scan_en_i", {"scan_mode_i": 1, "trst_ni": 0, "tck_i": 0}, 3, 1
    ),
}


class Cycle(NamedTuple):
    """One tester cycle."""

    pulse: bool
    inputs: str
    expected: str
    mask: str


@dataclass
class Pattern:
    """A pattern file in memory."""

    header: dict
    inputs: list[str]
    outputs: list[str]
    cycles: list[Cycle]


def is_flop(typ: str) -> bool:
    """True for a flip-flop cell type."""
    return bool(FLOP_TYPE_RE.match(typ))


def statements(lines: Iterable[str]) -> Iterable[str]:
    """Verilog statements without line comments, read line by line."""
    part: list[str] = []
    for line in lines:
        text = line.split("//", 1)[0]
        part.append(text)
        if ";" in text:
            yield "".join(part).strip()
            part = []


def parse_netlist(lines: Iterable[str]) -> Netlist:
    """A flat netlist in the layout of the flow.  Filler, tap and diode cells are left out."""
    net = Netlist([], [], {}, [])
    for stmt in statements(lines):
        stmt = stmt.removeprefix("endmodule").strip()
        word = stmt.split(None, 1)[0] if stmt else ""
        if word == "assign":
            dst, src = stmt[6:-1].split("=")
            net.assigns.append((norm(dst), norm(src)))
        elif word in ("input", "output"):
            m = DECL_RE.match(stmt)
            if not m:
                raise SystemExit(f"declaration not understood: {stmt[:80]}")
            base = norm(m[4])
            bits = [f"{base}[{i}]" for i in range(int(m[3]), int(m[2]) + 1)] if m[2] else [base]
            (net.inputs if word == "input" else net.outputs).extend(bits)
        elif word.startswith(("sky130_", "rv32i_cpu_top")) and not FILLER_RE.match(word):
            m = INST_RE.match(stmt)
            if not m:
                raise SystemExit(f"instance not understood: {stmt[:80]}")
            if m[1] == "rv32i_cpu_top":
                raise SystemExit(
                    "the netlist holds a macro instance: flatten it first (flatten_netlist.py)"
                )
            net.cells[norm(m[2])] = Cell(
                m[1], norm(m[2]), {p: norm(n) for p, n in PIN_RE.findall(m[3])}
            )
    return net


def _and(values: list[int | None]) -> int | None:
    return 0 if 0 in values else (None if None in values else 1)


def _or(values: list[int | None]) -> int | None:
    return 1 if 1 in values else (None if None in values else 0)


def _not(value: int | None) -> int | None:
    return None if value is None else 1 - value


def cell_value(typ: str, pins: dict[str, str], value: Callable[[str], int | None]) -> int | None:
    """Three-valued output of a combinational Sky130 cell.

    None is an unknown value, and also the value of a cell that is not modelled."""
    base = re.sub(r"_\d+$", "", typ.split("__")[-1])

    def pin(name: str) -> int | None:
        got = value(pins[name]) if name in pins else None
        return _not(got) if name.endswith("_N") else got

    if base.startswith(("buf", "clkbuf", "dlygate", "dlymetal", "clkdlybuf")):
        return pin("A")
    if base.startswith(("inv", "clkinv")):
        return _not(pin("A"))
    if base == "mux2":
        sel, low, high = pin("S"), pin("A0"), pin("A1")
        if sel is None:
            return low if low == high else None
        return high if sel else low
    simple = SIMPLE_RE.match(base)
    if simple:
        values = [pin(p) for p in pins if re.match(r"[A-D](_N)?$", p)]
        result = _and(values) if simple[1] in ("and", "nand") else _or(values)
        return _not(result) if simple[1] in ("nand", "nor") else result
    compound = COMPOUND_RE.match(base)
    if compound:
        first, widths, inverted = compound[1], compound[2], compound[3]
        groups = [
            [pin(p) for p in pins if re.match(letter + r"\d(_N)?$", p)]
            for letter in "ABCD"[: len(widths)]
        ]
        result = _or([_and(g) for g in groups]) if first == "a" else _and([_or(g) for g in groups])
        return _not(result) if inverted else result
    return None


def gate_parity(cell: Cell, data: str) -> bool | None:
    """True if an open gate inverts its `data` input.

    None if the gate cannot pass the input, or can pass it in both senses."""
    others = [p for p in cell.pins if p not in OUT_PINS and p != data]
    senses = set()
    for word in range(2 ** len(others)):
        held = {p: (word >> k) & 1 for k, p in enumerate(others)}
        low, high = (
            cell_value(cell.typ, {p: p for p in cell.pins}, (held | {data: v}).get) for v in (0, 1)
        )
        if low is not None and high is not None and low != high:
            senses.add(bool(low))
    return senses.pop() if len(senses) == 1 else None


class _Tracer:
    def __init__(self, net: Netlist, consts: dict[str, int]) -> None:
        self.net = net
        self.consts = consts
        self.driver = {
            n: (i, p) for i, c in net.cells.items() for p, n in c.pins.items() if p in OUT_PINS
        }
        self.alias = dict(net.assigns)
        self.known: dict[str, int | None] = {}

    def constant(self, name: str) -> int | None:
        """Value of a net that the held pins fix, else None."""
        if name in self.consts:
            return self.consts[name]
        if name in ("1'b0", "1'b1"):
            return int(name[-1])
        if name not in self.known:
            self.known[name] = None
            if name in self.alias:
                self.known[name] = self.constant(self.alias[name])
            elif name in self.driver:
                cell = self.net.cells[self.driver[name][0]]
                if not is_flop(cell.typ) and not LATCH_RE.match(cell.typ):
                    self.known[name] = cell_value(cell.typ, cell.pins, self.constant)
        return self.known[name]

    def back(self, name: str, end: str | None = None, gates: int = 3) -> tuple[str, str, bool]:
        """What is behind `name` on the shift path: (kind, instance or port, inverted).

        The kind is 'flop', 'port' or 'other'.

        With `end`, the walk also passes a gate of the scan output that has one input which leads
        to the flop `end`."""
        inverted = False
        for _ in range(100000):
            if name in self.alias:
                name = self.alias[name]
                continue
            if name not in self.driver:
                return "port", name, inverted
            inst, pin = self.driver[name]
            cell = self.net.cells[inst]
            if is_flop(cell.typ):
                return ("flop" if pin == "Q" else "other"), inst, inverted
            if BUF_RE.match(cell.typ) or INV_RE.match(cell.typ):
                inverted ^= bool(INV_RE.match(cell.typ))
                name = cell.pins["A"]
            elif MUX2_RE.match(cell.typ) and self.constant(cell.pins["S"]) is not None:
                name = cell.pins[f"A{self.constant(cell.pins['S'])}"]
            elif end and gates:
                inputs = [p for p in cell.pins if p not in OUT_PINS]
                found = {p: self.back(cell.pins[p], end, gates - 1) for p in inputs}
                legs = [p for p in inputs if found[p][:2] == ("flop", end)]
                parity = gate_parity(cell, legs[0]) if len(legs) == 1 else None
                if parity is None:
                    return "other", inst, inverted
                return "flop", end, inverted ^ parity ^ found[legs[0]][2]
            else:
                return "other", inst, inverted
        return "other", "a loop", inverted


def trace_chains(
    net: Netlist, consts: dict[str, int], scan_in: str = "scan_in_i", scan_out: str = "scan_out_o"
) -> list[Chain]:
    """One chain for each scan-in bit, checked against the scan-out bit of the same index."""
    tracer = _Tracer(net, consts)
    follower: dict[str, tuple[str, bool]] = {}
    heads: dict[str, tuple[str, bool]] = {}
    flops = [i for i, c in net.cells.items() if SCAN_FLOP_RE.match(c.typ)]
    for inst in flops:
        kind, who, inverted = tracer.back(net.cells[inst].pins["SCD"])
        table = follower if kind == "flop" else heads
        if kind == "other":
            raise SystemExit(f"{inst}: SCD is not driven by a flop or a port, cell {who}")
        if who in table:
            raise SystemExit(f"{who}: Q feeds more than one SCD pin")
        table[who] = (inst, inverted)
    chains = []
    for index in range(sum(n.startswith(scan_in + "[") for n in net.inputs)):
        head = heads.get(f"{scan_in}[{index}]")
        if not head:
            raise SystemExit(f"{scan_in}[{index}] has no chain")
        order, parity = [head[0]], head[1]
        while order[-1] in follower:
            inst, inverted = follower[order[-1]]
            order.append(inst)
            parity ^= inverted
        kind, who, inverted = tracer.back(f"{scan_out}[{index}]", end=order[-1])
        if kind != "flop" or who != order[-1]:
            raise SystemExit(
                f"{scan_out}[{index}] does not lead to {order[-1]}, the end of chain {index}"
            )
        chains.append(Chain(order, parity ^ inverted))
    lost = len(flops) - sum(len(c.flops) for c in chains)
    if lost:
        raise SystemExit(f"{lost} scan flops are on no chain")
    return chains


def stream(length: int, flush: int, random_bits: int, seed: int) -> list[int]:
    """The bits of one chain: the period-4 flush, then a pseudo-random part.

    The flush alone cannot show a latency error of a multiple of four stages."""
    rng = random.Random(seed)
    bits = ([0, 0, 1, 1] * math.ceil(flush / 4))[:flush]
    return (bits + [rng.getrandbits(1) for _ in range(random_bits)] + [0] * length)[:length]


def build_patterns(
    net: Netlist, chains: list[Chain], protocol: Protocol, flush: int, random_bits: int, seed: int
) -> Pattern:
    """Entry, reset pulse, shift of all chains and exit, as tester cycles."""
    inputs = list(net.inputs)
    outputs = [n for n in net.outputs if n.startswith("scan_out_o[")]
    column = {n: k for k, n in enumerate(inputs)}
    missing = [
        n
        for n in (protocol.clock, protocol.reset, protocol.scan_en, *protocol.consts)
        if n not in column
    ]
    if missing:
        raise SystemExit(f"the netlist has no input {missing}")
    pins = [0] * len(inputs)
    unknown, off = "x" * len(outputs), "0" * len(outputs)
    cycles: list[Cycle] = []
    phases: list[dict] = []

    def drive(values: dict[str, int]) -> None:
        for name, value in values.items():
            pins[column[name]] = value

    def cycle(pulse: bool, expected: str = unknown, mask: str = off) -> None:
        cycles.append(Cycle(pulse, "".join(map(str, pins)), expected, mask))

    def phase(name: str) -> None:
        phases.append({"name": name, "first_cycle": len(cycles)})

    phase("entry")
    drive({n: 0 for n in protocol.consts} | {protocol.reset: 1})
    cycle(False)
    drive(protocol.consts)
    cycle(False)
    for _ in range(protocol.entry_pulses + protocol.spare_pulses):
        cycle(True)
    phase("reset")
    drive({protocol.reset: 0})
    cycle(False)
    cycle(True)
    drive({protocol.reset: 1})
    cycle(False)
    drive({protocol.scan_en: 1})
    cycle(False)

    phase("shift")
    longest = max(len(c.flops) for c in chains)
    driven = flush + random_bits
    total = driven + longest
    bits = [stream(total, flush, random_bits, seed * 1000 + k) for k in range(len(chains))]
    for t in range(total):
        drive({f"scan_in_i[{k}]": bits[k][t] for k in range(len(chains))})
        expected, mask = "", ""
        for k, chain in enumerate(chains):
            seen = t - len(chain.flops)
            # only the driven bits and the zeros that follow them are compared
            mask += "1" if seen >= 0 else "0"
            expected += str(bits[k][seen] ^ chain.inverted) if seen >= 0 else "x"
        cycle(True, expected, mask)

    phase("exit")
    drive({protocol.scan_en: 0})
    cycle(False)
    drive({n: 0 for n in protocol.consts if protocol.consts[n]})
    cycle(False)

    header = {
        "format": FORMAT,
        "clock": protocol.clock,
        "inputs": inputs,
        "outputs": outputs,
        "chains": [
            {"index": k, "length": len(c.flops), "inverted": c.inverted}
            for k, c in enumerate(chains)
        ],
        "flush_bits": flush,
        "random_bits": random_bits,
        "seed": seed,
        "cycles": len(cycles),
        "pulses": sum(c.pulse for c in cycles),
        "phases": phases,
    }
    return Pattern(header, inputs, outputs, cycles)


def write_pattern(pattern: Pattern, path: Path) -> None:
    """Write the header line and one line for each cycle."""
    with Path(path).open("w", encoding="utf-8") as out:
        out.write(json.dumps(pattern.header) + "\n")
        for c in pattern.cycles:
            out.write(f"{int(c.pulse)} {c.inputs} {c.expected} {c.mask}\n")


def read_pattern(path: Path) -> Pattern:
    """Read a pattern file and check its cycle count."""
    with Path(path).open(encoding="utf-8") as src:
        header = json.loads(src.readline())
        if header.get("format") != FORMAT:
            raise SystemExit(f"{path}: not a {FORMAT} file")
        cycles = [Cycle(p == "1", i, e, m) for p, i, e, m in (line.split() for line in src)]
    if len(cycles) != header["cycles"]:
        raise SystemExit(f"{path}: {len(cycles)} cycles, the header says {header['cycles']}")
    return Pattern(header, header["inputs"], header["outputs"], cycles)


def shift_start(pattern: Pattern) -> int:
    """First cycle of the shift phase."""
    return next(int(p["first_cycle"]) for p in pattern.header["phases"] if p["name"] == "shift")


def to_stim(pattern: Pattern, every_bit: bool) -> tuple[list[str], list[tuple[int, int]]]:
    """Stimulus lines of tools/dft/funcgrade/fsim, and the (step, cycle) of each strobe.

    `every_bit` strobes only the cycles in which all outputs are compared.  Use it for fault
    grading: the simulator has no mask, so a strobe must not see a bit that the tester does not
    compare."""
    lines: list[str] = []
    strobed: list[tuple[int, int]] = []
    held = ["?"] * len(pattern.inputs)
    clock = pattern.header["clock"]
    held[pattern.inputs.index(clock)] = "0"
    for index, cycle in enumerate(pattern.cycles):
        changes = [
            f"{pattern.inputs[k]} {v}"
            for k, v in enumerate(cycle.inputs)
            if v != held[k] and pattern.inputs[k] != clock
        ]
        held = [v if pattern.inputs[k] != clock else "0" for k, v in enumerate(cycle.inputs)]
        if index == 0:
            changes.append(f"{clock} 0")
        strobe = ("0" not in cycle.mask) if every_bit else ("1" in cycle.mask)
        if strobe:
            strobed.append((len(lines), index))
        lines.append(" ".join([str(int(strobe)), *changes]))
        if cycle.pulse:
            lines.append(f"0 {clock} 1")
            lines.append(f"0 {clock} 0")
    return lines, strobed


def compare(pattern: Pattern, good_trace: Iterable[str]) -> tuple[int, int]:
    """(bits compared, mismatches) of the good machine.

    The trace is the `.good` file of fsim after a run on the `good` stimulus."""
    rows = iter(good_trace)
    names = next(rows).split()
    order = [names.index(n) for n in pattern.outputs]
    strobed = dict(to_stim(pattern, every_bit=False)[1])
    compared = bad = 0
    for row in rows:
        step, values = row.split()
        cycle = pattern.cycles[strobed.pop(int(step))]
        for k, j in enumerate(order):
            if cycle.mask[k] == "1":
                compared += 1
                bad += values[j] != cycle.expected[k]
    if not compared:
        raise SystemExit("no compared bit: the trace is empty")
    if strobed:
        raise SystemExit(f"the trace stops early: {len(strobed)} strobes are missing")
    return compared, bad


def keep_outputs(model: str, outputs: list[str]) -> str:
    """The fsim model with only the given outputs, so that no other pin detects a fault."""
    keep = set(outputs)
    return "".join(
        ln
        for ln in model.splitlines(keepends=True)
        if not ln.startswith("o ") or ln.split()[1] in keep
    )


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    sub = ap.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("gen")
    gen.add_argument("--netlist", required=True, type=Path)
    gen.add_argument("--preset", required=True, choices=sorted(PRESETS))
    gen.add_argument("--out", required=True, type=Path)
    gen.add_argument("--flush", type=int, default=64)
    gen.add_argument("--random", type=int, default=1024)
    gen.add_argument("--seed", type=int, default=1)
    stim = sub.add_parser("stim")
    stim.add_argument("--pattern", required=True, type=Path)
    stim.add_argument("--good", required=True, type=Path)
    stim.add_argument("--grade", required=True, type=Path)
    stim.add_argument(
        "--model", type=Path, help="fsim model.txt, cut down to the scan outputs in place"
    )
    check = sub.add_parser("check")
    check.add_argument("--pattern", required=True, type=Path)
    check.add_argument("--good-trace", required=True, type=Path)
    a = ap.parse_args(argv)
    if a.command == "gen":
        with a.netlist.open(encoding="utf-8", errors="replace") as src:
            net = parse_netlist(src)
        protocol = PRESETS[a.preset]
        pattern = build_patterns(
            net, trace_chains(net, protocol.consts), protocol, a.flush, a.random, a.seed
        )
        write_pattern(pattern, a.out)
        print(json.dumps({k: pattern.header[k] for k in ("chains", "cycles", "pulses")}))
        return 0
    pattern = read_pattern(a.pattern)
    if a.command == "stim":
        a.good.write_text("\n".join(to_stim(pattern, every_bit=False)[0]) + "\n", encoding="utf-8")
        a.grade.write_text("\n".join(to_stim(pattern, every_bit=True)[0]) + "\n", encoding="utf-8")
        if a.model:
            a.model.write_text(
                keep_outputs(a.model.read_text(encoding="utf-8"), pattern.outputs), encoding="utf-8"
            )
        return 0
    with a.good_trace.open(encoding="utf-8") as src:
        compared, bad = compare(pattern, src)
    print(f"compared {compared} mismatches {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
