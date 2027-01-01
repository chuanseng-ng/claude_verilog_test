#!/usr/bin/env python3
"""Proof of the chain-test detections from a good-machine evaluation of the netlist.

usage: chain_excite.py --netlist FLAT.v --preset macro|soc --pattern p.chain
                       --liberty LIB --out p.json

A pin fault on the scan data or scan enable of flop f changes only the value that f captures.  If
the faulty device gives every compared bit, then each flop has the value of the good machine.  Thus
one shift pulse in which the good machine gives f a known data value that differs from its scan
data proves a detection of the scan enable stuck at 0, for each initial state.  The scan data
faults need both values on the scan data.

Doc: tm:ch:dft-architecture:chain-test
"""

import argparse
import importlib.util
import json
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chain_test as ct  # noqa: E402

Rails = tuple[int, int]  # one bit for each pulse: the value can be 0, the value can be 1
Cube = tuple[int, ...]


def _liberty_parser() -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "funcgrade" / "model.py"
    spec = importlib.util.spec_from_file_location("funcgrade_model", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cell_functions(
    liberty: Path, types: set[str]
) -> dict[tuple[str, str], tuple[list[str], list[Cube], list[Cube]]]:
    """(cell type, output pin) to (input pins, cubes of the value 0, cubes of the value 1)."""
    lib = _liberty_parser()
    found = {}
    for typ, cell in lib.liberty_cells(liberty, types).items():
        if cell["seq"]:
            continue
        for pin, text in cell["out"].items():
            if text:
                node = lib.parse_expr(text)
                pins = lib.names_of(node)
                found[(typ, pin)] = (pins, lib.primes(node, pins, 0), lib.primes(node, pins, 1))
    return found


@dataclass
class Proof:
    """Result of one proof."""

    flops: dict[str, dict]  # per flop: chain, position, edge, sce0, scd0, scd1, pulses
    compared: int
    mismatches: int


class _Machine:  # pylint: disable=too-few-public-methods
    """Good machine over all shift pulses at once.  Bit t is the value before pulse t."""

    def __init__(self, net: ct.Netlist, chains: list[ct.Chain], pattern: ct.Pattern, liberty: Path):
        start = ct.shift_start(pattern)
        end = next(p["first_cycle"] for p in pattern.header["phases"] if p["name"] == "exit")
        self.cycles = pattern.cycles[start:end]
        self.full = (1 << len(self.cycles)) - 1
        self.net = net
        self.unknown: Rails = (self.full, self.full)
        self.values: dict[str, Rails] = {
            "1'b0": (self.full, 0),
            "1'b1": (0, self.full),
        }
        for k, name in enumerate(pattern.inputs):
            one = int("".join(c.inputs[k] for c in reversed(self.cycles)), 2)
            self.values[name] = (self.full ^ one, one)
        self.values[pattern.header["clock"]] = self.unknown
        self.alias = dict(net.assigns)
        self.driver = {
            n: (i, p) for i, c in net.cells.items() for p, n in c.pins.items() if p in ct.OUT_PINS
        }
        self.chain_flops = {f for c in chains for f in c.flops}
        types = {
            c.typ
            for c in net.cells.values()
            if c.typ.startswith("sky130_fd_sc_hd__") and not ct.is_flop(c.typ)
        }
        self.funcs = cell_functions(liberty, types)

    def _needs(self, name: str) -> tuple[list[str], tuple[str, str] | None]:
        if name in self.alias:
            return [self.alias[name]], None
        if name not in self.driver:
            return [], None
        inst, pin = self.driver[name]
        cell = self.net.cells[inst]
        if inst in self.chain_flops:
            return ([cell.pins["SCD"]] if pin == "Q" else []), (inst, pin)
        func = self.funcs.get((cell.typ, pin))
        if func is None or any(p not in cell.pins for p in func[0]):
            return [], (inst, pin)
        return [cell.pins[p] for p in func[0]], (inst, pin)

    def _compute(self, name: str, needs: list[str], who: tuple[str, str] | None) -> Rails:
        if who is None:
            return self.values.get(needs[0], self.unknown) if needs else self.unknown
        inst, pin = who
        cell = self.net.cells[inst]
        if inst in self.chain_flops:
            if pin != "Q":
                return self.unknown
            can0, can1 = self.values.get(needs[0], self.unknown)
            return ((can0 << 1) | 1) & self.full, ((can1 << 1) | 1) & self.full
        func = self.funcs.get((cell.typ, pin))
        if func is None or len(needs) != len(func[0]):
            return self.unknown
        rails = [self.values.get(n, self.unknown) for n in needs]
        out = []
        for cubes in func[1:]:
            total = 0
            for cube in cubes:
                term = self.full
                for value, pin_rails in zip(cube, rails):
                    if value != 2:
                        term &= pin_rails[value]
                total |= term
            out.append(total)
        return out[0], out[1]

    def _order(self, targets: list[str]) -> list[tuple[str, list[str], tuple[str, str] | None]]:
        """The nets that the targets need, each after the nets that it reads."""
        order, done, open_nets = [], set(self.values), {}
        todo = list(targets)
        while todo:
            net = todo[-1]
            if net in done:
                todo.pop()
                continue
            if net not in open_nets:
                open_nets[net] = self._needs(net)
                todo.extend(n for n in open_nets[net][0] if n not in done and n not in open_nets)
                continue
            order.append((net, *open_nets.pop(net)))
            done.add(net)
            todo.pop()
        return order

    def solve(self, targets: list[str]) -> dict[str, Rails]:
        """Rails of the target nets.  A value is released after its last reader, to bound memory.

        A net on a combinational loop is unknown."""
        order = self._order(targets)
        readers = Counter(n for _, needs, _ in order for n in needs)
        keep = set(targets) | set(self.values)
        for net, needs, who in order:
            self.values[net] = self._compute(net, needs, who)
            for name in needs:
                readers[name] -= 1
                if not readers[name] and name not in keep:
                    self.values.pop(name, None)
        return {n: self.values.get(n, self.unknown) for n in targets}


class _ClockWalk:  # pylint: disable=too-few-public-methods
    """Clock sense of nets of one netlist.  The driver maps are built one time."""

    def __init__(self, net: ct.Netlist, clock: str) -> None:
        self.cells = net.cells
        self.clock = clock
        self.alias = dict(net.assigns)
        self.driver = {
            n: (i, p)
            for i, c in net.cells.items()
            for p, n in c.pins.items()
            if p in (*ct.OUT_PINS, "GCLK")
        }
        self.memo: dict[str, bool | None] = {}

    def sense(self, name: str, depth: int = 3) -> bool | None:
        """True if the net gives the clock port inverted, False if not, None if it is no clock.

        The walk passes buffers, clock gates and gates with one input that leads to the clock.  The
        replay of the good machine, not this function, shows that the gates are open."""
        if name not in self.memo:
            self.memo[name] = self._walk(name, depth)
        return self.memo[name]

    def _walk(self, at: str, depth: int) -> bool | None:
        inverted = False
        while True:
            if at in self.alias:
                at = self.alias[at]
                continue
            if at not in self.driver:
                return inverted if at == self.clock else None
            inst, pin = self.driver[at]
            cell = self.cells[inst]
            if pin == "GCLK":
                at = cell.pins["CLK"]
                continue
            inputs = [p for p in cell.pins if p not in ct.OUT_PINS]
            if len(inputs) == 1:
                inverted ^= bool(ct.INV_RE.match(cell.typ))
                at = cell.pins[inputs[0]]
                continue
            if depth == 0 or ct.is_flop(cell.typ):
                return None
            found = {p: self.sense(cell.pins[p], depth - 1) for p in inputs}
            legs = [p for p in inputs if found[p] is not None]
            parity = ct.gate_parity(cell, legs[0]) if len(legs) == 1 else None
            return None if parity is None else inverted ^ parity ^ bool(found[legs[0]])


def clock_sense(net: ct.Netlist, name: str, clock: str) -> bool | None:
    """Clock sense of one net, see _ClockWalk.sense."""
    return _ClockWalk(net, clock).sense(name)


def _clock_senses(net: ct.Netlist, chains: list[ct.Chain], protocol: ct.Protocol) -> dict:
    """Clock sense of each chain flop: False rising, True falling, None not traced to the clock."""
    walk = _ClockWalk(net, protocol.clock)
    sense = {}
    for flop in (f for c in chains for f in c.flops):
        pins = net.cells[flop].pins
        got = walk.sense(pins.get("CLK", pins.get("CLK_N", "")))
        sense[flop] = None if got is None else got ^ ("CLK_N" in pins)
    return sense


def _compare(
    machine: _Machine, pattern: ct.Pattern, values: dict[str, Rails]
) -> Iterator[tuple[int, int]]:
    for k, name in enumerate(pattern.outputs):
        can0, can1 = values[name]
        mask = int("".join(c.mask[k] for c in reversed(machine.cycles)), 2)
        one = int(
            "".join("1" if c.expected[k] == "1" else "0" for c in reversed(machine.cycles)), 2
        )
        known = mask & (can0 ^ can1)
        yield known.bit_count(), (known & (can1 ^ one)).bit_count()


def _pulses(found: tuple[int, int, int], to_output: int) -> int | None:
    if not all(found):
        return None
    return max((bits & -bits).bit_length() - 1 for bits in found) + to_output + 1


def prove(
    net: ct.Netlist,
    chains: list[ct.Chain],
    protocol: ct.Protocol,
    pattern: ct.Pattern,
    liberty: Path,
) -> Proof:
    """Which scan pin faults of each chain flop the shift of the pattern must detect."""
    machine = _Machine(net, chains, pattern, liberty)
    sense = _clock_senses(net, chains, protocol)
    pins = [net.cells[f].pins for c in chains for f in c.flops]
    nets = [p["SCD"] for p in pins] + [p["D"] for p in pins if "D" in p] + pattern.outputs
    values = machine.solve(nets)
    total = len(machine.cycles)
    flops = {}
    for index, chain in enumerate(chains):
        length = len(chain.flops)
        for place, flop in enumerate(chain.flops):
            # Pulses whose capture at `flop` still arrives at the scan output.  A state bit that
            # the good machine knows before a pulse was captured early enough to be compared.
            last = total - 1 - length + place
            window = (1 << (last + 1)) - 1 if last >= 0 else 0
            scd0, scd1 = values[net.cells[flop].pins["SCD"]]
            known_scd = window & (scd0 ^ scd1)
            data = net.cells[flop].pins.get("D")
            d0, d1 = values[data] if data else machine.unknown
            differ = known_scd & (d0 ^ d1) & (d1 ^ scd1)
            if sense[flop] is not False:  # the data of a falling-edge flop sees a later state
                differ = 0
            flops[flop] = {
                "chain": index,
                "position": place,
                "edge": {False: "rising", True: "falling", None: "untraced"}[sense[flop]],
                "sce0": bool(differ),
                "scd0": bool(known_scd & scd1),
                "scd1": bool(known_scd & scd0),
                # least number of shift pulses that proves all three faults
                "pulses": _pulses((differ, known_scd & scd1, known_scd & scd0), length - place),
            }
    counts = list(_compare(machine, pattern, values))
    return Proof(flops, sum(c for c, _ in counts), sum(b for _, b in counts))


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    ap.add_argument("--netlist", required=True, type=Path)
    ap.add_argument("--preset", required=True, choices=sorted(ct.PRESETS))
    ap.add_argument("--pattern", required=True, type=Path)
    ap.add_argument("--liberty", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    with a.netlist.open(encoding="utf-8", errors="replace") as src:
        net = ct.parse_netlist(src)
    protocol = ct.PRESETS[a.preset]
    chains = ct.trace_chains(net, protocol.consts)
    proof = prove(net, chains, protocol, ct.read_pattern(a.pattern), a.liberty)
    a.out.write_text(json.dumps(proof.__dict__), encoding="utf-8")
    flops = proof.flops.values()
    summary = {k: sum(f[k] for f in flops) for k in ("sce0", "scd0", "scd1")}
    summary |= {e: sum(f["edge"] == e for f in flops) for e in ("rising", "falling", "untraced")}
    summary |= {"flops": len(proof.flops), "compared": proof.compared}
    summary["pulses"] = max((f["pulses"] for f in flops if f["pulses"]), default=0)
    print(json.dumps(summary | {"mismatches": proof.mismatches}))
    return 1 if proof.mismatches or not proof.compared else 0


if __name__ == "__main__":
    sys.exit(main())
