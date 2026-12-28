#!/usr/bin/env python3
"""Reset value of the PC in a committed Sky130 CPU macro netlist.

The netlist is simulated from reset in three-valued logic (0, 1, unknown) with every input held still,
and the PC is read back over the macro's own APB port. No net name of an internal register is needed:
synthesis does not keep them. Cell functions come from the sky130_fd_sc_hd cell names and pin names,
so no PDK is needed.
SRAM outputs are unknown. An unknown cell type or an unknown result is an error, never a pass.

Doc: tm:mod:macro-param-check
"""

from __future__ import annotations

import gzip
import re
from pathlib import Path

X = 2
_PREFIX = "sky130_fd_sc_hd__"
_PHYSICAL = ("decap", "fill", "tapvpwrvgnd", "diode", "tap")
_OUTPUT_PINS = ("X", "Y", "Q", "HI", "LO")
_BUFFERS = (
    "buf",
    "clkbuf",
    "dlygate4sd1",
    "dlygate4sd3",
    "dlymetal6s2s",
    "dlymetal6s4s",
    "clkdlybuf4s25",
    "clkdlybuf4s50",
)
_INVERTERS = ("inv", "clkinv", "clkinvlp", "bufinv")
_PIN_RE = re.compile(r"\.(\w+)\s*\(\s*(\{[^}]*\}|\\\S+\s|[^()\s]+)?\s*\)")
PC_APB_ADDR = 0x008


class NetlistError(Exception):
    """The netlist could not be evaluated."""


def _not(a: int) -> int:
    return X if a == X else 1 - a


def _and(vals: list[int]) -> int:
    if 0 in vals:
        return 0
    return X if X in vals else 1


def _or(vals: list[int]) -> int:
    if 1 in vals:
        return 1
    return X if X in vals else 0


def _xor(vals: list[int]) -> int:
    return X if X in vals else sum(vals) & 1


def _mux(sel: int, d0: int, d1: int) -> int:
    if sel == X:
        return d0 if d0 == d1 else X
    return d1 if sel else d0


def cell_function(base: str, pins: list[str]):
    """Return fn(values) for a combinational cell. ``values`` follows ``pins``; _N pins are inverted first."""
    inverted = [p.endswith("_N") for p in pins]

    def bubbles(v: list[int]) -> list[int]:
        return [_not(a) if inv else a for a, inv in zip(v, inverted)]

    if base in _BUFFERS:
        return lambda v: v[0]
    if base in _INVERTERS:
        return lambda v: _not(v[0])
    gate = re.fullmatch(r"(and|nand|or|nor|xor|xnor)\d(b{0,2})", base)
    if gate:
        op = {"and": _and, "nand": _and, "or": _or, "nor": _or, "xor": _xor, "xnor": _xor}[gate[1]]
        if gate[1] in ("nand", "nor", "xnor"):
            return lambda v: _not(op(bubbles(v)))
        return lambda v: op(bubbles(v))
    compound = re.fullmatch(r"([ao])[\db]+([ao])(i?)", base)
    if compound and compound[1] != compound[2]:
        inner, outer = (_and, _or) if compound[1] == "a" else (_or, _and)
        groups: dict[str, list[int]] = {}
        for i, p in enumerate(pins):
            groups.setdefault(p[0], []).append(i)
        members = list(groups.values())

        def fn(v: list[int]) -> int:
            b = bubbles(v)
            out = outer([inner([b[i] for i in m]) for m in members])
            return _not(out) if compound[3] else out

        return fn
    if base in ("mux2", "mux2i"):
        a0, a1, s = (pins.index(p) for p in ("A0", "A1", "S"))
        inv = base == "mux2i"
        return lambda v: _not(_mux(v[s], v[a0], v[a1])) if inv else _mux(v[s], v[a0], v[a1])
    if base == "mux4":
        a = [pins.index(f"A{i}") for i in range(4)]
        s0, s1 = pins.index("S0"), pins.index("S1")
        return lambda v: _mux(v[s1], _mux(v[s0], v[a[0]], v[a[1]]), _mux(v[s0], v[a[2]], v[a[3]]))
    raise NetlistError(f"unknown cell type {_PREFIX}{base}")


class Netlist:
    def __init__(self, text: str) -> None:
        self.ids: dict[str, int] = {}
        self.const0 = self._net("1'b0")
        self.const1 = self._net("1'b1")
        self.inputs: set[str] = set()
        comb: list[tuple[object, list[int], int]] = []  # (fn, input nets, output net)
        self.flops: list[tuple[int, int, int, int]] = []  # (d, scd, sce, q)
        text = re.sub(r"\(\*.*?\*\)|//[^\n]*", "", text, flags=re.S)
        for stmt in text.split(";"):
            stmt = stmt.strip()
            if not stmt:
                continue
            word = stmt.split(None, 1)[0]
            if word == "assign":
                lhs, rhs = stmt[len("assign") :].split("=", 1)
                comb.append((lambda v: v[0], [self._net(rhs)], self._net(lhs)))
            elif word == "input":
                self._declare_input(stmt)
            elif word.startswith(_PREFIX):
                self._cell(word, stmt, comb)
            elif word not in (
                "module",
                "endmodule",
                "wire",
                "output",
                "inout",
            ) and not word.startswith(("sky130_sram_", "sky130_ef_sc_hd__decap")):
                raise NetlistError(f"unexpected statement: {stmt[:80]!r}")
        self.order = self._levelise(comb)
        self.val = [X] * len(self.ids)
        self.val[self.const0], self.val[self.const1] = 0, 1

    def _net(self, name: str) -> int:
        name = " ".join(name.split()).lstrip("\\").replace(" [", "[")
        return self.ids.setdefault(name, len(self.ids))

    def _declare_input(self, stmt: str) -> None:
        m = re.fullmatch(r"input\s+(?:\[(\d+):(\d+)\]\s*)?(\S+)", stmt)
        if not m:
            raise NetlistError(f"unreadable input declaration: {stmt[:80]!r}")
        hi, lo, name = m.groups()
        for i in range(int(lo or 0), int(hi or 0) + 1):
            self.inputs.add(name if hi is None else f"{name}[{i}]")

    def _cell(self, cell_type: str, stmt: str, comb: list) -> None:
        base = re.sub(r"_\d+$", "", cell_type[len(_PREFIX) :])
        if base.startswith(_PHYSICAL):
            return
        pins = {p: n for p, n in _PIN_RE.findall(stmt[stmt.index("(") :]) if n}
        if base == "conb":
            for pin, value in (("HI", self.const1), ("LO", self.const0)):
                if pin in pins:
                    comb.append((lambda v: v[0], [value], self._net(pins[pin])))
            return
        if base in ("sdfxtp", "dfxtp"):
            q = self._net(pins["Q"])
            d = self._net(pins["D"])
            scd = self._net(pins["SCD"]) if "SCD" in pins else d
            sce = self._net(pins["SCE"]) if "SCE" in pins else self.const0
            self.flops.append((d, scd, sce, q))
            return
        outs = [p for p in pins if p in _OUTPUT_PINS]
        if not outs and base in (*_BUFFERS, *_INVERTERS):
            return  # unconnected output (clock-tree load cell)
        if len(outs) != 1:
            raise NetlistError(f"{cell_type}: cannot tell the output pin among {sorted(pins)}")
        ins = [p for p in pins if p != outs[0]]
        comb.append(
            (cell_function(base, ins), [self._net(pins[p]) for p in ins], self._net(pins[outs[0]]))
        )

    def _levelise(self, comb: list) -> list:
        driver = {out: i for i, (_, _, out) in enumerate(comb)}
        waiting = [0] * len(comb)
        users: dict[int, list[int]] = {}
        for i, (_, ins, _) in enumerate(comb):
            for n in ins:
                if n in driver:
                    waiting[i] += 1
                    users.setdefault(driver[n], []).append(i)
        ready = [i for i, w in enumerate(waiting) if not w]
        order = []
        while ready:
            i = ready.pop()
            order.append(comb[i])
            for u in users.get(i, ()):
                waiting[u] -= 1
                if not waiting[u]:
                    ready.append(u)
        if len(order) != len(comb):
            raise NetlistError("combinational loop in the netlist")
        return order

    def set(self, port: str, value: int) -> None:
        if port not in self.inputs:
            raise NetlistError(f"no input port {port}")
        if port in self.ids:  # a port with no load has no net
            self.val[self.ids[port]] = value

    def get_bus(self, name: str, width: int) -> list[int]:
        return [self.val[self.ids[f"{name}[{i}]"]] for i in range(width)]

    def settle(self) -> None:
        val = self.val
        for fn, ins, out in self.order:
            val[out] = fn([val[n] for n in ins])

    def clock(self) -> None:
        """One clock. Every flop takes its value at once; a falling-edge flop only feeds the MBIST compare."""
        self.settle()
        val = self.val
        nxt = [_mux(val[sce], val[d], val[scd]) for d, scd, sce, _ in self.flops]
        for (_, _, _, q), v in zip(self.flops, nxt):
            val[q] = v


def reset_pc(path: str | Path) -> int:
    """PC of the macro after reset, read on APB address 0x008 while the first fetch is stalled."""
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        net = Netlist(fh.read())
    for port in net.inputs:
        net.set(port, 0)  # arready = 0: the first instruction fetch stays stalled
    for _ in range(4):
        net.clock()
    net.set("rst_n_i", 1)
    for _ in range(4):
        net.clock()
    for i in range(12):
        net.set(f"apb_paddr_i[{i}]", (PC_APB_ADDR >> i) & 1)
    net.set("apb_psel_i", 1)
    net.clock()
    net.set("apb_penable_i", 1)
    net.clock()
    net.settle()
    bits = net.get_bus("apb_prdata_o", 32)
    if X in bits:
        raise NetlistError(
            "PC read back with unknown bits: "
            + "".join("x" if b == X else str(b) for b in reversed(bits))
        )
    return sum(b << i for i, b in enumerate(bits))
