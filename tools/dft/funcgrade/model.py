#!/usr/bin/env python3
"""Build a gate-level simulation model from a flat structural netlist and a Liberty file.

usage: model.py --netlist FLAT.v --liberty LIB --faults FAULTS.json --out DIR

FAULTS.json is a list of {"inst", "pin", "stuck"}. Every faulted pin gets a force node: an output pin is a stem
fault, an input pin a branch fault. DIR receives model.txt and cells.h (the cell functions for fsim.cpp).
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

TOKEN = re.compile(r"\s*([A-Za-z_][\w$]*|[01]|[!&|^()']|\*|\+)")
CONN = re.compile(r"\.(\w+)\(\s*(\{[^}]*\}|[^()]*?)\s*\)(?=\s*(?:,|$))", re.S)
SKIP = ("decap", "fill", "tapvpwrvgnd", "diode")


def parse_expr(text: str) -> Any:
    """Parse a Liberty boolean expression into nested tuples ("v", name) / ("!", a) / (op, a, b)."""
    toks = TOKEN.findall(text)
    pos = 0

    def peek() -> str:
        return toks[pos] if pos < len(toks) else ""

    def take() -> str:
        nonlocal pos
        pos += 1
        return str(toks[pos - 1])

    def atom() -> Any:
        tok = take()
        if tok == "!":
            return ("!", atom())
        if tok == "(":
            node = expr_or()
            take()
        elif tok in ("0", "1"):
            node = ("c", int(tok))
        else:
            node = ("v", tok)
        while peek() == "'":
            take()
            node = ("!", node)
        return node

    def expr_xor() -> Any:
        node = atom()
        while peek() == "^":
            take()
            node = ("^", node, atom())
        return node

    def expr_and() -> Any:
        node = expr_xor()
        while peek() and peek() not in ("|", "+", ")"):
            if peek() in ("&", "*"):
                take()
            node = ("&", node, expr_xor())
        return node

    def expr_or() -> Any:
        node = expr_and()
        while peek() in ("|", "+"):
            take()
            node = ("|", node, expr_and())
        return node

    return expr_or()


def names_of(node: Any) -> list[str]:
    if node[0] == "v":
        return [node[1]]
    if node[0] == "c":
        return []
    out: list[str] = []
    for child in node[1:]:
        out += [n for n in names_of(child) if n not in out]
    return out


def evaluate(node: Any, env: dict[str, int]) -> int:
    op = node[0]
    if op == "v":
        return env[node[1]]
    if op == "c":
        return int(node[1])
    if op == "!":
        return 1 - evaluate(node[1], env)
    a, b = evaluate(node[1], env), evaluate(node[2], env)
    return a & b if op == "&" else a | b if op == "|" else a ^ b


def primes(node: Any, pins: list[str], value: int) -> list[tuple[int, ...]]:
    """Prime implicants of the on-set (value 1) or off-set (value 0); 2 in a cube means don't care."""
    table = {
        bits: evaluate(node, dict(zip(pins, bits))) for bits in itertools.product((0, 1), repeat=len(pins))
    }

    def implicant(cube: tuple[int, ...]) -> bool:
        return all(table[m] == value for m in itertools.product(*[(0, 1) if c == 2 else (c,) for c in cube]))

    cubes = [c for c in itertools.product((0, 1, 2), repeat=len(pins)) if implicant(c)]
    return [
        c
        for c in cubes
        if not any(d != c and all(x == 2 or x == y for x, y in zip(d, c)) for d in cubes)
    ]


def cells_header(funcs: list[tuple[Any, list[str]]]) -> str:
    """C++ switch with the optimal three-valued evaluation of every function."""
    out = ["static inline void cell_eval(int t, const V *s, const int *in, V &o) {", "  switch (t) {"]
    for t, (node, pins) in enumerate(funcs):
        sums = []
        for value in (0, 1):
            terms = []
            for cube in primes(node, pins, value):
                lits = [f"s[in[{i}]].c{b}" for i, b in enumerate(cube) if b != 2]
                terms.append("(" + (" & ".join(lits) or "ALL") + ")")
            sums.append(" | ".join(terms) or "ZERO")
        out.append(f"  case {t}: o.c0 = {sums[0]}; o.c1 = {sums[1]}; break;")
    out += ["  }", "}", ""]
    return "\n".join(out)


def lib_blocks(text: str) -> Iterator[tuple[str, str, str]]:
    """Yield (kind, args, body) for every group directly inside text."""
    head = re.compile(r"(\w+)\s*\(([^()]*)\)\s*\{")
    pos = 0
    while m := head.search(text, pos):
        depth, i = 1, m.end()
        while depth:
            i = min(j for j in (text.find("{", i), text.find("}", i)) if j >= 0)
            depth += 1 if text[i] == "{" else -1
            i += 1
        yield m[1], m[2].strip().strip('"'), text[m.end() : i - 1]
        pos = i


def lib_attr(body: str, key: str) -> str | None:
    m = re.search(rf'\b{key}\s*:\s*"?([^";]*)"?\s*;', body)
    return m[1].strip() if m else None


def liberty_cells(path: Path, wanted: set[str]) -> dict[str, dict[str, Any]]:
    text = path.read_text()
    cells: dict[str, dict[str, Any]] = {}
    for m in re.finditer(r'^\s*cell\s*\("?(\w+)"?\)\s*\{', text, re.M):
        if m[1] not in wanted:
            continue
        depth, i = 1, m.end()
        while depth:
            i = min(j for j in (text.find("{", i), text.find("}", i)) if j >= 0)
            depth += 1 if text[i] == "{" else -1
            i += 1
        cell: dict[str, Any] = {"in": [], "out": {}, "seq": None}
        for kind, args, body in lib_blocks(text[m.end() : i - 1]):
            if kind == "pin":
                if lib_attr(body, "direction") == "input":
                    cell["in"].append(args)
                elif lib_attr(body, "direction") == "output":
                    cell["out"][args] = lib_attr(body, "function")
            elif kind in ("ff", "latch"):
                state = [a.strip().strip('"') for a in args.split(",")]
                keys = ("next_state", "clocked_on", "clear", "preset", "data_in", "enable")
                cell["seq"] = {"kind": kind, "state": state, **{k: lib_attr(body, k) for k in keys}}
        cells[m[1]] = cell
    missing = wanted - set(cells)
    if missing:
        raise SystemExit(f"cells not in Liberty: {sorted(missing)[:5]}")
    return cells


def statements(path: Path) -> Iterator[str]:
    buf: list[str] = []
    with path.open() as fh:
        for line in fh:
            line = line.split("//")[0].rstrip("\n")
            buf.append(line)
            if line.rstrip().endswith(";") or line.strip() == "endmodule":
                yield " ".join(buf).strip()
                buf = []


def ident(text: str) -> str:
    text = text.strip()
    return text[1:].strip() if text.startswith("\\") else text.replace(" ", "")


class Netlist:
    """Flat netlist: port names, assign aliases and cell instances (physical-only cells dropped)."""

    def __init__(self, path: Path) -> None:
        self.inputs: list[str] = []
        self.outputs: list[str] = []
        self.assigns: list[tuple[str, str]] = []
        self.insts: list[tuple[str, str, dict[str, Any]]] = []
        for st in statements(path):
            word = st.split(None, 1)[0] if st else ""
            if word in ("input", "output"):
                m = re.match(r"\w+\s*(?:\[(\d+):(\d+)\]\s*)?(.*);", st)
                assert m
                base = ident(m[3])
                bits = [f"{base}[{i}]" for i in range(int(m[2]), int(m[1]) + 1)] if m[1] else [base]
                (self.inputs if word == "input" else self.outputs).extend(bits)
            elif word == "assign":
                lhs, rhs = st[6:-1].split("=")
                self.assigns.append((ident(lhs), ident(rhs)))
            elif word.startswith("sky130_"):
                if any(s in word for s in SKIP):
                    continue
                m = re.match(r"(\w+)\s+(\\\S+|[\w$]+)\s*\((.*)\)\s*;", st, re.S)
                assert m, st[:200]
                conns: dict[str, Any] = {}
                for pin, net in CONN.findall(m[3].strip()):
                    if net.startswith("{"):
                        conns[pin] = [ident(p) for p in net[1:-1].split(",")][::-1]
                    else:
                        conns[pin] = ident(net) if net.strip() else None
                self.insts.append((m[1], ident(m[2]), conns))


class Model:
    def __init__(self, netlist: Netlist, lib: Path, faults: list[dict[str, Any]]) -> None:
        self.nets: dict[str, int] = {}
        self.lines: list[str] = []
        self.funcs: list[tuple[Any, list[str]]] = []
        self.func_id: dict[str, int] = {}
        self.cache: dict[str, list[tuple[Any, list[str]]]] = {}
        parent: dict[str, str] = {}

        def root(n: str) -> str:
            while n in parent:
                n = parent[n]
            return n

        for lhs, rhs in netlist.assigns:
            a, b = root(lhs), root(rhs)
            if a != b:
                parent[a] = b
        self.root = root
        self.zero, self.one = self.net("1'b0"), self.net("1'b1")
        sites: dict[tuple[str, str], list[int]] = {}
        for k, f in enumerate(faults):
            sites.setdefault((f["inst"], f["pin"]), []).append(k)
        self.found: set[int] = set()
        std = {t for t, _, _ in netlist.insts if not t.startswith("sky130_sram")}
        cells = liberty_cells(lib, std)
        for ctype, name, conns in netlist.insts:
            if ctype.startswith("sky130_sram"):
                self.sram(ctype, name, conns)
                continue
            self.cell(cells[ctype], ctype, name, conns, sites, faults)
        for n in netlist.inputs:
            self.lines.append(f"i {n} {self.net(n)}")
        for n in netlist.outputs:
            self.lines.append(f"o {n} {self.net(n)}")

    def net(self, name: str) -> int:
        name = self.root(name)
        return self.nets.setdefault(name, len(self.nets))

    def new(self) -> int:
        return self.net(f"$n{len(self.nets)}")

    def gate(self, expr: str | tuple[Any, list[str]], env: dict[str, int], out: int) -> None:
        node, pins = (parse_expr(expr), []) if isinstance(expr, str) else expr
        pins = pins or names_of(node)
        key = f"{node}|{pins}"
        if key not in self.func_id:
            self.func_id[key] = len(self.funcs)
            self.funcs.append((node, pins))
        args = " ".join(str(env[p]) for p in pins)
        self.lines.append(f"g {self.func_id[key]} {out} {len(pins)} {args}".rstrip())

    def force(self, keys: Iterable[int], src: int, out: int, faults: list[dict[str, Any]]) -> None:
        for k in keys:
            mid = self.new()
            self.lines.append(f"x {k} {mid} {src} {faults[k]['stuck']}")
            self.found.add(k)
            src = mid
        self.gate("A", {"A": src}, out)

    def cell(
        self,
        cell: dict[str, Any],
        ctype: str,
        name: str,
        conns: dict[str, Any],
        sites: dict[tuple[str, str], list[int]],
        faults: list[dict[str, Any]],
    ) -> None:
        env: dict[str, int] = {}
        for pin in cell["in"]:
            net = conns.get(pin)
            env[pin] = self.net(net) if net is not None else self.new()
            if (name, pin) in sites:
                branch = self.new()
                self.force(sites[name, pin], env[pin], branch, faults)
                env[pin] = branch
        outs: dict[str, int] = {}
        for pin in cell["out"]:
            net = conns.get(pin)
            outs[pin] = self.net(net) if net is not None else self.new()
            if (name, pin) in sites:
                raw = self.new()
                self.force(sites[name, pin], raw, outs[pin], faults)
                outs[pin] = raw
        seq = cell["seq"]
        if "sdlclkp" in ctype:  # latch transparent while CLK is low, GCLK = CLK and the latched enable
            nclk, en, lat = self.new(), self.new(), self.new()
            self.gate("!CLK", env, nclk)
            self.gate("GATE | SCE", env, en)
            self.lines.append(f"l {lat} {en} {nclk}")
            self.gate("CLK & L", {**env, "L": lat}, outs["GCLK"])
            return
        if seq is None:
            for pin, out in outs.items():
                func = cell["out"][pin]
                if func is None:
                    raise SystemExit(f"{ctype}.{pin} has no function")
                self.gate(func, env, out)
            return
        iq = self.new()
        iqn = self.new()
        self.gate("!A", {"A": iq}, iqn)
        state = {seq["state"][0]: iq, seq["state"][1]: iqn}

        def node(expr: str | None) -> int:
            if expr is None:
                return -1
            out = self.new()
            self.gate(expr, env, out)
            return out

        if seq["kind"] == "ff":
            d, clk = node(seq["next_state"]), node(seq["clocked_on"])
            clr, pre = node(seq["clear"]), node(seq["preset"])
            self.lines.append(f"f {iq} {d} {clk} {clr} {pre}")
        else:
            if seq["clear"] or seq["preset"]:
                raise SystemExit(f"{ctype}: latch with clear or preset")
            self.lines.append(f"l {iq} {node(seq['data_in'])} {node(seq['enable'])}")
        for pin, out in outs.items():
            self.gate(cell["out"][pin], state, out)

    def sram(self, ctype: str, name: str, conns: dict[str, Any]) -> None:
        m = re.search(r"_(\d+)x(\d+)_\d+$", ctype)
        assert m
        width, depth = int(m[1]), int(m[2])

        def bus(pin: str, size: int) -> str:
            val = conns.get(pin)
            bits = val if isinstance(val, list) else [val] if val else []
            ids = [self.net(b) if b is not None else self.new() for b in bits]
            ids += [self.new() for _ in range(size - len(ids))]
            return " ".join(map(str, ids))

        abits = depth.bit_length() - 1
        ports = [bus(p, 1) for p in ("clk0", "csb0", "web0")] + [bus("wmask0", 4)]
        ports += [bus("addr0", abits), bus("din0", width), bus("dout0", width)]
        ports += [bus("clk1", 1), bus("csb1", 1), bus("addr1", abits), bus("dout1", width)]
        self.lines.append(f"s {depth} {width} {abits} " + " ".join(ports))

    def write(self, out: Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        (out / "cells.h").write_text(cells_header(self.funcs))
        head = f"n {len(self.nets)} {self.zero} {self.one}\n"
        (out / "model.txt").write_text(head + "\n".join(self.lines) + "\n")


def build(netlist: Path, lib: Path, faults: list[dict[str, Any]], out: Path) -> Model:
    model = Model(Netlist(netlist), lib, faults)
    model.write(out)
    return model


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("netlist", "liberty", "faults", "out"):
        ap.add_argument(f"--{name}", type=Path, required=True)
    args = ap.parse_args()
    faults = json.loads(args.faults.read_text())
    model = build(args.netlist, args.liberty, faults, args.out)
    lost = [f for k, f in enumerate(faults) if k not in model.found]
    print(f"nets {len(model.nets)} lines {len(model.lines)} functions {len(model.funcs)}")
    print(f"faults {len(faults)} placed {len(model.found)} unplaced {len(lost)} {lost[:3]}")
    if lost:
        raise SystemExit("unplaced faults")


if __name__ == "__main__":
    main()
