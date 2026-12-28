#!/usr/bin/env python3
"""Shift simulation of the scan chains of a flat Sky130 netlist, in pin scan and TAP scan mode.

usage: scan_shift_sim.py NETLIST --lib LIBERTY --clock-port P [--clock-port P]
           --pin-mode port=v,... --pin-length k:n,... [--pin-force-net net=v]
           [--tap-mode port=v,... --tap-length k:n,...] [--tap-force-net net=v]
           [--tap-clock-net net] [--force-net net=v] [--blocked-net net]
           [--expect-tap-held N] [--seed S]

The cell functions come from the Liberty file. All values are three-valued (0, 1, unknown). Every
flop output is unknown unless a --force-net, --pin-force-net or --tap-force-net names its net, so a
scan control that depends on a flop fails. --pin-force-net states what the protocol sets before the
first shift (the clock switch settled on the test clock).

Each mode sets the listed ports. It then checks, for every scan flop (sky130_fd_sc_hd__sdf*):
  - the clock follows the test clock (--clock-port, or --tap-clock-net in TAP mode), which gives the
    flop its edge;
  - SCE is 1 (the flop shifts) or, in TAP mode only, 0 (it holds: exactly --expect-tap-held flops);
  - for a flop that shifts, RESET_B and SET_B are 1.
It traces SCD and scan_out_o[k] back through the gates to the flop or the port that they follow.
Then it shifts random bits into scan_in_i[k] with the clock edges of the flops. scan_out_o[k]
must give
the same bits after exactly n - 1 cycles, where n is the chain length of --pin-length or
--tap-length. That fails for a chain of another length and for a falling-edge flop behind a
rising-edge flop.
--blocked-net: with that net at 0, no scan flop shifts and every scan_out_o[k] is 0 (the wipe gate).

Exit 0 when all checks pass, 1 otherwise.
Doc: tm:ch:dft-architecture
"""

from __future__ import annotations

import argparse
import random
import re
import sys
from collections.abc import Callable

import numpy as np

Value = int | None  # None is unknown
Expr = Callable[[dict[str, Value]], Value]

_CELL_RE = re.compile(r"\n\s*(sky130_\w+)\s+(\\\S+\s|\w+)\s*\((.*?)\);", re.S)
_PIN_RE = re.compile(r"\.(\w+)\(([^()]*)\)")
_TOKEN_RE = re.compile(r"\s*([A-Za-z_]\w*|[01]|[()!'&*|+^])")
_SEQ_RE = re.compile(r"sky130_fd_sc_hd__(sdf|df|edf|sedf|dlx|dlr|lpflow_inputisolatch)")
_SCAN_RE = re.compile(r"sky130_fd_sc_hd__s\w*df\w*")
_ICG_RE = re.compile(r"sky130_fd_sc_hd__s?dlclkp_")


def norm(net: str) -> str:
    """Drop the escape backslash and the blanks of a Verilog net or instance name."""
    out: str = net.strip().replace("\\", "").replace(" ", "")
    return out


def parse_function(text: str) -> Expr:
    """Compile a Liberty function string into a three-valued evaluator over the input pin values."""
    tokens: list[str] = _TOKEN_RE.findall(text)
    pos = 0

    def peek() -> str:
        return tokens[pos] if pos < len(tokens) else ""

    def take() -> str:
        nonlocal pos
        tok = tokens[pos]
        pos += 1
        return tok

    def parse_or() -> Expr:
        terms = [parse_xor()]
        while peek() in ("|", "+"):
            take()
            terms.append(parse_xor())
        return terms[0] if len(terms) == 1 else _or(terms)

    def parse_xor() -> Expr:
        left = parse_and()
        while peek() == "^":
            take()
            left = _xor(left, parse_and())
        return left

    def parse_and() -> Expr:
        terms = [parse_unary()]
        while True:
            tok = peek()
            if tok in ("&", "*"):
                take()
            elif not (tok == "(" or tok == "!" or tok in ("0", "1") or re.match(r"[A-Za-z_]", tok)):
                break
            terms.append(parse_unary())
        return terms[0] if len(terms) == 1 else _and(terms)

    def parse_unary() -> Expr:
        tok = take()
        if tok == "!":
            return _not(parse_unary())
        if tok == "(":
            node = parse_or()
            take()
        elif tok in ("0", "1"):
            node = _const(int(tok))
        else:
            node = _var(tok)
        while peek() == "'":
            take()
            node = _not(node)
        return node

    return parse_or()


def _const(v: int) -> Expr:
    return lambda _env: v


def _var(name: str) -> Expr:
    return lambda env: env.get(name)


def _not(a: Expr) -> Expr:
    def ev(env: dict[str, Value]) -> Value:
        v = a(env)
        return None if v is None else 1 - v

    return ev


def _and(terms: list[Expr]) -> Expr:
    def ev(env: dict[str, Value]) -> Value:
        vals = [t(env) for t in terms]
        if 0 in vals:
            return 0
        return None if None in vals else 1

    return ev


def _or(terms: list[Expr]) -> Expr:
    def ev(env: dict[str, Value]) -> Value:
        vals = [t(env) for t in terms]
        if 1 in vals:
            return 1
        return None if None in vals else 0

    return ev


def _xor(a: Expr, b: Expr) -> Expr:
    def ev(env: dict[str, Value]) -> Value:
        x, y = a(env), b(env)
        return None if x is None or y is None else x ^ y

    return ev


def read_liberty(path: str) -> dict[str, dict[str, Expr]]:
    """Return {cell: {output pin: evaluator}} for every output pin that has a function."""
    cells: dict[str, dict[str, Expr]] = {}
    cell = pin = ""
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = re.match(r'\s*cell\s*\("?([\w]+)"?\)', line)
            if m:
                cell, pin = m.group(1), ""
                cells[cell] = {}
                continue
            m = re.match(r'\s*pin\s*\("?([\w\[\]]+)"?\)', line)
            if m:
                pin = m.group(1)
                continue
            m = re.match(r'\s*function\s*:\s*"(.*)"\s*;', line)
            if m and cell and pin:
                cells[cell][pin] = parse_function(m.group(1))
    return cells


class Netlist:
    """A flat netlist: cells with their pin nets, and the driver of every net."""

    def __init__(self, path: str, lib: dict[str, dict[str, Expr]]) -> None:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        self.lib = lib
        self.cells: dict[str, tuple[str, dict[str, str]]] = {}
        self.driver: dict[str, tuple[str, str]] = {}
        for typ, name, body in _CELL_RE.findall(text):
            name = norm(name)
            pins = {p: norm(n) for p, n in _PIN_RE.findall(body)}
            self.cells[name] = (typ, pins)
            for p, net in pins.items():
                if p in lib.get(typ, {}) or p in ("Q", "Q_N", "GCLK"):
                    self.driver[net] = (name, p)
        self.scan_flops = [c for c, (t, _p) in self.cells.items() if _SCAN_RE.fullmatch(t)]


class Evaluation:
    """Three-valued values of the nets for one set of fixed nets (ports and forced nets)."""

    def __init__(
        self, nl: Netlist, fixed: dict[str, Value], latches: dict[str, Value] | None = None
    ) -> None:
        self.nl = nl
        self.values: dict[str, Value] = dict(fixed)
        # clock-gate enables from the evaluation with the clock low (None: this is that one)
        self.icg_enable = latches

    def value(self, net: str) -> Value:
        """Return the value of a net."""
        if net in self.values:
            return self.values[net]
        if net in ("1'b0", "1'h0"):
            return 0
        if net in ("1'b1", "1'h1"):
            return 1
        stack = [net]
        busy = set()
        while stack:
            cur = stack[-1]
            if cur in self.values:
                stack.pop()
                continue
            drv = self.nl.driver.get(cur)
            if (
                drv is None
                or _SEQ_RE.match(self.nl.cells[drv[0]][0])
                and not _ICG_RE.match(self.nl.cells[drv[0]][0])
            ):
                self.values[cur] = None
                stack.pop()
                continue
            typ, pins = self.nl.cells[drv[0]]
            out = drv[1]
            inputs = {
                p: n for p, n in pins.items() if p not in self.nl.lib.get(typ, {}) and p != "GCLK"
            }
            need = [n for n in inputs.values() if n not in self.values and not n.startswith("1'")]
            if need and cur not in busy:
                busy.add(cur)
                stack.extend(need)
                continue
            env = {
                p: (self.values.get(n) if not n.startswith("1'") else int(n[-1]))
                for p, n in inputs.items()
            }
            if _ICG_RE.match(typ):
                self.values[cur] = self._clock_gate(cur, env)
            elif out in self.nl.lib.get(typ, {}):
                self.values[cur] = self.nl.lib[typ][out](env)
            else:
                self.values[cur] = None
            stack.pop()
        return self.values[net]

    def _clock_gate(self, net: str, env: dict[str, Value]) -> Value:
        """GCLK = CLK and the enable latched while CLK was low."""
        clk = env.get("CLK")
        if clk == 0:
            return 0
        if self.icg_enable is None:
            return None
        enable = self.icg_enable.get(net)
        return None if clk is None or enable is None else clk & enable

    def gate_enables(self) -> dict[str, Value]:
        """Return {GCLK net: GATE or SCE} of every clock gate, from this (clock low) evaluation."""
        out: dict[str, Value] = {}
        for typ, pins in self.nl.cells.values():
            if not _ICG_RE.match(typ):
                continue
            gate, sce = self.value(pins["GATE"]), self.value(pins["SCE"]) if "SCE" in pins else 0
            out[pins["GCLK"]] = 1 if 1 in (gate, sce) else (None if None in (gate, sce) else 0)
        return out

    def source(self, net: str, is_source: Callable[[str], bool]) -> tuple[str, str, int]:
        """Follow the net back to what it copies.

        Return (kind, name, inversions). kind is flop, port, const or bad.
        """
        odd = 0
        for _ in range(512):
            if net.startswith("1'"):
                return ("const", net, odd)
            drv = self.nl.driver.get(net)
            if drv is None:
                return ("port", net, odd)
            typ, pins = self.nl.cells[drv[0]]
            if is_source(drv[0]) and drv[1] in ("Q", "Q_N"):
                return ("flop", drv[0], odd ^ (drv[1] == "Q_N"))
            func = self.nl.lib.get(typ, {}).get(drv[1])
            if func is None or _SEQ_RE.match(typ):
                return ("bad", f"{typ} {drv[0]}", odd)
            env = {p: self.value(n) for p, n in pins.items() if p not in self.nl.lib[typ]}
            follows = []
            for pin, val in env.items():
                if val is None:
                    low, high = func({**env, pin: 0}), func({**env, pin: 1})
                    if low is not None and high is not None and low != high:
                        follows.append((pin, int(low)))
            if len(follows) != 1:
                return ("bad", f"{typ} {drv[0]} follows {len(follows)} inputs", odd)
            pin, inv = follows[0]
            odd ^= inv
            net = pins[pin]
        return ("bad", "path too long", odd)


def _assign(items: list[str]) -> dict[str, int]:
    out = {}
    for item in ",".join(items).split(","):
        if item:
            key, val = item.rsplit("=", 1)
            out[norm(key)] = int(val)
    return out


def _lengths(text: str) -> dict[int, int]:
    return {int(k): int(n) for k, n in (item.split(":") for item in text.split(",") if item)}


def analyse_mode(
    nl: Netlist,
    label: str,
    ports: dict[str, int],
    forced: dict[str, int],
    clocks: list[str],
    chains: int,
) -> tuple[
    list[str],
    dict[str, int],
    dict[str, int],
    dict[str, tuple[str, str, int]],
    dict[int, tuple[str, str, int]],
]:
    """Evaluate one mode. Return problems, SCE, falling flags, SCD sources, scan_out sources."""
    problems: list[str] = []
    fixed: dict[str, Value] = dict(ports)
    fixed.update(forced)
    low = Evaluation(nl, {**fixed, **{c: 0 for c in clocks}})
    high = Evaluation(nl, {**fixed, **{c: 1 for c in clocks}}, low.gate_enables())
    sce: dict[str, int] = {}
    falling: dict[str, int] = {}
    bad_clock: list[str] = []
    bad_reset: list[str] = []
    bad_sce: list[str] = []
    for name in nl.scan_flops:
        _typ, pins = nl.cells[name]
        enable = low.value(pins["SCE"])
        if enable is None or high.value(pins["SCE"]) != enable:
            bad_sce.append(name)
            continue
        sce[name] = enable
        if not enable:
            continue  # it takes functional data: its clock and reset are not scan controls
        for pin in ("RESET_B", "SET_B"):
            if pin in pins and not (low.value(pins[pin]) == 1 and high.value(pins[pin]) == 1):
                bad_reset.append(f"{name}.{pin}")
        pin = "CLK" if "CLK" in pins else "CLK_N"
        wave = (low.value(pins[pin]), high.value(pins[pin]))
        if wave not in ((0, 1), (1, 0)):
            bad_clock.append(name)
            continue
        falling[name] = int(wave == (1, 0)) ^ int(pin == "CLK_N")
    for what, items in (
        ("SCE is not constant", bad_sce),
        ("clock does not follow the test clock", bad_clock),
        ("reset or set is not held inactive", bad_reset),
    ):
        if items:
            problems.append(f"{label}: {len(items)} scan flops: {what} (first: {items[:3]})")
    scan = set(nl.scan_flops)
    scd: dict[str, tuple[str, str, int]] = {}
    for name, enable in sce.items():
        if not enable:
            continue
        kind, who, odd = low.source(nl.cells[name][1]["SCD"], scan.__contains__)
        if kind not in ("flop", "port") or odd:
            problems.append(f"{label}: SCD of {name} follows {kind} {who} (inverted {odd})")
        scd[name] = (kind, who, odd)
    outs: dict[int, tuple[str, str, int]] = {}
    for k in range(chains):
        net = f"scan_out_o[{k}]"
        if net in nl.driver:
            outs[k] = low.source(net, scan.__contains__)
    return problems, sce, falling, scd, outs  # type: ignore[return-value]


def shift(
    label: str,
    sce: dict[str, int],
    falling: dict[str, int],
    scd: dict[str, tuple[str, str, int]],
    outs: dict[int, tuple[str, str, int]],
    lengths: dict[int, int],
    seed: int,
) -> list[str]:
    """Shift random bits through every chain and compare scan_out with the delayed scan_in."""
    problems: list[str] = []
    flops = [f for f, v in sce.items() if v and f in falling and f in scd]
    index = {f: i for i, f in enumerate(flops)}
    n = len(flops)
    n_ports = max(lengths) + 1
    src = np.zeros(n, dtype=np.int64)
    feeds: dict[str, int] = {}
    for f, i in index.items():
        kind, who, _odd = scd[f]
        if kind == "flop" and who in index:
            src[i] = index[who]
        elif kind == "port" and re.fullmatch(r"scan_in_i\[(\d+)\]", who):
            src[i] = n + int(who[who.index("[") + 1 : -1])
        else:
            problems.append(f"{label}: SCD of {f} comes from {who}, which does not shift")
            return problems
        if kind == "flop":
            feeds[who] = feeds.get(who, 0) + 1
    tree = [f for f, c in feeds.items() if c > 1 and c > 0]
    fall = np.array([falling[f] for f in flops], dtype=bool)
    total = 2 * max(lengths.values()) + 64
    rng = random.Random(seed)
    stimulus = np.array(
        [[rng.getrandbits(1) for _ in range(n_ports)] for _ in range(total)], dtype=np.int8
    )
    state = np.zeros(n + n_ports, dtype=np.int8)
    ends: dict[int, int] = {}
    for k in lengths:
        if k not in outs or outs[k][0] != "flop" or outs[k][1] not in index or outs[k][2]:
            problems.append(
                f"{label}: scan_out_o[{k}] does not follow a shifting flop: {outs.get(k)}"
            )
            return problems
        ends[k] = index[outs[k][1]]
    seen = {k: np.zeros(total, dtype=np.int8) for k in lengths}
    for t in range(total):
        state[n:] = stimulus[t]
        for edge in (~fall, fall):  # rising edge, then falling edge
            state[:n][edge] = state[src[edge]]
        for k, i in ends.items():
            seen[k][t] = state[i]
    covered = 0
    for k, length in sorted(lengths.items()):
        walk, cur = [], outs[k][1]
        visited = set()
        while cur in index and cur not in visited:
            visited.add(cur)
            walk.append(cur)
            kind, who, _odd = scd[cur]
            cur = who
        covered += len(walk)
        if len(walk) != length or cur != f"scan_in_i[{k}]":
            problems.append(
                f"{label}: chain {k} has {len(walk)} flops from {cur}, "
                f"expected {length} from scan_in_i[{k}]"
            )
        lat = length - 1
        if not np.array_equal(seen[k][lat:], stimulus[: total - lat, k]):
            wrong = int(np.count_nonzero(seen[k][lat:] != stimulus[: total - lat, k]))
            problems.append(
                f"{label}: chain {k} does not shift {length} positions: "
                f"{wrong} of {total - lat} bits differ"
            )
    if covered != n:
        problems.append(
            f"{label}: {n} flops shift, {covered} are on the chains "
            f"({len(tree)} nets feed two SCD pins)"
        )
    print(
        f"{label}: {n} flops shift ({int(fall.sum())} on the falling edge), lengths "
        f"{[len_ for _k, len_ in sorted(lengths.items())]}, {total} shift cycles"
    )
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the checks of both modes."""
    ap = argparse.ArgumentParser()
    ap.add_argument("netlist")
    ap.add_argument("--lib", required=True)
    ap.add_argument("--chains", type=int, default=8)
    ap.add_argument("--clock-port", action="append", required=True)
    ap.add_argument("--pin-mode", action="append", required=True)
    ap.add_argument("--pin-length", required=True)
    ap.add_argument("--tap-mode", action="append")
    ap.add_argument("--tap-length")
    ap.add_argument("--tap-force-net", action="append", default=[])
    ap.add_argument("--pin-force-net", action="append", default=[])
    ap.add_argument("--tap-clock-net", action="append", default=[])
    ap.add_argument("--force-net", action="append", default=[])
    ap.add_argument("--blocked-net")
    ap.add_argument("--expect-tap-held", type=int)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)

    nl = Netlist(a.netlist, read_liberty(a.lib))
    forced = _assign(a.force_net)
    clocks = [norm(c) for c in a.clock_port]
    problems: list[str] = []
    pin_forced = {**forced, **_assign(a.pin_force_net)}
    modes = [("pin mode", _assign(a.pin_mode), pin_forced, clocks, _lengths(a.pin_length))]
    if a.tap_mode:
        tap_clocks = [norm(c) for c in a.tap_clock_net] or clocks
        modes.append(
            (
                "TAP mode",
                _assign(a.tap_mode),
                {**forced, **_assign(a.tap_force_net)},
                tap_clocks,
                _lengths(a.tap_length),
            )
        )
    print(f"{len(nl.cells)} cells, {len(nl.scan_flops)} scan flops")
    for label, ports, fnets, clk, lengths in modes:
        found, sce, falling, scd, outs = analyse_mode(nl, label, ports, fnets, clk, a.chains)
        problems += found
        held = sum(1 for v in sce.values() if not v)
        if label == "pin mode" and held:
            problems.append(f"{label}: {held} scan flops have SCE = 0")
        if label == "TAP mode" and a.expect_tap_held is not None and held != a.expect_tap_held:
            problems.append(
                f"{label}: {held} scan flops have SCE = 0, expected {a.expect_tap_held}"
            )
        if label == "TAP mode":
            print(f"{label}: {held} scan flops hold (SCE = 0)")
        problems += shift(label, sce, falling, scd, outs, lengths, a.seed)
        if a.blocked_net:
            blocked = Evaluation(nl, {**ports, **fnets, norm(a.blocked_net): 0})
            shifting = [f for f in nl.scan_flops if blocked.value(nl.cells[f][1]["SCE"]) != 0]
            open_outs = [k for k in lengths if blocked.value(f"scan_out_o[{k}]") != 0]
            if shifting or open_outs:
                problems.append(
                    f"{label}: with {a.blocked_net} = 0, {len(shifting)} flops still "
                    f"shift and scan_out {open_outs} "
                    "is not 0"
                )
    for p in problems[:30]:
        print("FAIL:", p)
    if not problems:
        print("PASS")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
