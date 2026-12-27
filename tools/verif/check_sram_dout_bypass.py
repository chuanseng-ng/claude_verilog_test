#!/usr/bin/env python3
"""Netlist check of the SRAM read-data bypass and of the SRAM observe flops.

Input: a Yosys JSON netlist of sky130_fd_sc_hd cells with the SRAM macros as black boxes, and the
Liberty file. The netlist must be flat: run `setattr -mod -unset keep_hierarchy; flatten` after
synthesis, before write_json.

1. With scan_mode_i = 1, no flop input pin (data, enable, set, reset, clock) and no top output may
   depend on an SRAM read-data net. The check
   propagates the constant, then follows a read-data net through a cell only if the cell output can
    change with it.
2. The same walk with scan_mode_i = 0 must reach endpoints (negative control).
3. Each port-0 input net of each SRAM must have a combinational path to an observe flop (obs_q).

Exit 0 when 1 and 2 hold and, with --require-observed, when 3 holds too. Exit 2 on a netlist it
cannot judge.

Usage:
    python3 tools/verif/check_sram_dout_bypass.py --netlist net.json --liberty hd.lib
    [--require-observed]

Doc: tm:ch:dft-architecture"""

import argparse
import collections
import itertools
import json
import pathlib
import re
import sys
from types import CodeType

SRAM_PREFIX = "sky130_sram_"
PORT0_INPUTS = ("csb0", "web0", "wmask0", "addr0", "din0")
Bit = int | str


def parse_liberty(text: str) -> tuple[dict[str, dict[str, str]], set[str]]:
    """Return {cell: {output pin: function}} and the set of sequential cells."""
    functions: dict[str, dict[str, str]] = {}
    sequential: set[str] = set()
    cell = pin = None
    for line in text.splitlines():
        if m := re.match(r'\s*cell\s*\(\s*"?([\w$]+)"?\s*\)', line):
            cell, pin = m.group(1), None
            functions[cell] = {}
        elif cell is None:
            continue
        elif re.match(r"\s*(ff|latch)\s*\(", line):
            sequential.add(cell)
        elif m := re.match(r'\s*pin\s*\(\s*"?(\w+)"?\s*\)', line):
            pin = m.group(1)
        elif pin and (m := re.match(r'\s*function\s*:\s*"([^"]+)"', line)):
            functions[cell][pin] = m.group(1)
    return functions, sequential


def compile_function(expr: str) -> tuple[list[str], CodeType]:
    """Return the pin names of a Liberty boolean function and its code object."""
    py = expr.replace("!", "~")
    names = sorted(set(re.findall(r"[A-Za-z_]\w*", py)))
    return names, compile(py, "<liberty>", "eval")


class Netlist:
    """Gates, flops and SRAM macros of one flat Yosys netlist."""

    def __init__(self, netlist: dict, liberty: str, top: str) -> None:
        functions, sequential = parse_liberty(liberty)
        module = netlist["modules"][top]
        self.ports = module["ports"]
        self.netnames = module["netnames"]
        self.gates: list[tuple[list[tuple[str, Bit]], Bit, list[str], CodeType]] = []
        self.flops: list[tuple[Bit, Bit]] = []  # (D, Q)
        self.seq_inputs: list[set[Bit]] = []  # all input pins of each sequential cell
        self.srams: list[tuple[str, dict[str, list[Bit]]]] = []
        for name, c in module["cells"].items():
            kind, conn = c["type"], c["connections"]
            if kind.startswith(SRAM_PREFIX):
                self.srams.append((name, conn))
            elif kind in sequential:
                self.flops.append((conn["D"][0], conn.get("Q", conn.get("Q_N"))[0]))
                self.seq_inputs.append(
                    {b for p, bits in conn.items() if p not in ("Q", "Q_N") for b in bits}
                )
            elif kind in functions and functions[kind]:
                for pin, expr in functions[kind].items():
                    if pin not in conn:
                        continue
                    names, code = compile_function(expr)
                    self.gates.append(([(n, conn[n][0]) for n in names], conn[pin][0], names, code))
            elif not kind.startswith("$scopeinfo"):
                raise ValueError(f"unknown cell type {kind} ({name})")
        self.loads: dict[Bit, list[int]] = collections.defaultdict(list)
        for i, (inputs, *_rest) in enumerate(self.gates):
            for _, bit in inputs:
                self.loads[bit].append(i)

    def constants(self, seed: dict[Bit, int]) -> dict[Bit, int]:
        """Nets that are constant when the nets of seed are."""
        value: dict[Bit, int] = {"0": 0, "1": 1, **seed}
        todo = list(range(len(self.gates)))
        while todo:
            i = todo.pop()
            out = self.gates[i][1]
            if out in value:
                continue
            seen = {self._eval(i, a) for a in self._assignments(i, value)}
            if len(seen) == 1:
                value[out] = seen.pop()
                todo.extend(self.loads.get(out, []))
        return value

    def _assignments(self, i: int, value: dict[Bit, int]):
        inputs = self.gates[i][0]
        free = sorted({bit for _, bit in inputs if bit not in value}, key=str)
        for combo in itertools.product((0, 1), repeat=len(free)):
            yield {
                **{bit: value[bit] for _, bit in inputs if bit in value},
                **dict(zip(free, combo)),
            }

    def _eval(self, i: int, bits: dict[Bit, int]) -> int:
        inputs, _, _, code = self.gates[i]
        # Liberty boolean, no builtins. pylint: disable-next=eval-used
        return int(eval(code, {}, {name: bits[bit] for name, bit in inputs})) & 1

    def fanout(self, starts: set[Bit], value: dict[Bit, int]) -> set[Bit]:
        """Nets whose value can depend on a start net, given the constants."""
        reached = set(starts)
        todo = list(starts)
        while todo:
            bit = todo.pop()
            for i in self.loads.get(bit, []):
                out = self.gates[i][1]
                if out in reached or out in value:
                    continue
                if any(
                    self._eval(i, {**a, bit: 0}) != self._eval(i, {**a, bit: 1})
                    for a in self._assignments(i, value)
                ):
                    reached.add(out)
                    todo.append(out)
        return reached

    def names_of(self, bit: Bit) -> list[str]:
        """Return every net name of a bit."""
        return [
            f"{n}[{v['bits'].index(bit)}]" for n, v in self.netnames.items() if bit in v["bits"]
        ]

    def endpoints(self, nets: set[Bit]) -> tuple[int, int]:
        """Count the flops and the top output bits that any of the nets reaches."""
        flops = sum(not nets.isdisjoint(pins) for pins in self.seq_inputs)
        outputs = sum(
            b in nets for p in self.ports.values() if p["direction"] == "output" for b in p["bits"]
        )
        return flops, outputs


def main() -> int:
    """Run the three checks and return the exit status."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--netlist", type=pathlib.Path, required=True)
    ap.add_argument("--liberty", type=pathlib.Path, required=True)
    ap.add_argument("--top", default="rv32i_cpu_top")
    ap.add_argument(
        "--require-observed", action="store_true", help="fail if an SRAM input net is not observed"
    )
    a = ap.parse_args()
    try:
        nl = Netlist(json.loads(a.netlist.read_text()), a.liberty.read_text(), a.top)
        scan_bit = nl.ports["scan_mode_i"]["bits"][0]
        dout = {b for _, c in nl.srams for pin in ("dout0", "dout1") for b in c.get(pin, [])}
    except (KeyError, ValueError) as e:
        print(f"ERROR: cannot judge the netlist: {e}")
        return 2
    if not nl.srams or not dout or not nl.flops:
        print("ERROR: no SRAM, no SRAM read-data net or no flop in the netlist")
        return 2

    ok = True
    for mode in (1, 0):
        flops, outputs = nl.endpoints(nl.fanout(dout, nl.constants({scan_bit: mode})))
        good = (flops + outputs == 0) if mode else flops > 0
        ok &= good
        print(
            f"{'PASS' if good else 'FAIL'}: scan_mode_i={mode}: "
            f"{flops} flops and {outputs} output bits "
            f"depend on {len(dout)} SRAM read-data nets"
        )

    observe_q = {b for n, v in nl.netnames.items() if "obs_q" in n for b in v["bits"]}
    observe_d = {d for d, q in nl.flops if q in observe_q}
    missing, constant, total = [], 0, 0
    const = nl.constants({})
    for name, conn in nl.srams:
        for pin in PORT0_INPUTS:
            for k, bit in enumerate(conn[pin]):
                total += 1
                if bit in const:
                    constant += 1
                elif not nl.fanout({bit}, const) & observe_d:
                    missing.append(f"{name} {pin}[{k}]")
    print(
        f"observe: {len(observe_d)} observe flops; "
        f"{total} SRAM port-0 input bits, {constant} constant, "
        f"{len(missing)} not observed"
    )
    for m in missing[:20]:
        print(f"  not observed: {m}")
    print(f"flops: {len(nl.flops)}")
    if a.require_observed and missing:
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
