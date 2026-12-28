#!/usr/bin/env python3
"""Prove the capture constraints of the cut tools on the scan netlist by load, capture and unload.

usage: capture_proof.py NETLIST --lib LIBERTY --map map.json --exclusions exclusions.json
                        --pair cut_pair.blif --fall cut_fall.blif --cut cut.blif
                        --port-mode p=v,... --force-net net=v [--patterns N] [--seed S]
                        [--negative no-constraint|no-alias]

NETLIST is the scan netlist of the flow, not the prepared netlist of the cut. Each pattern loads
random bits through the chains, with the clock edges of the flops, captures on the gates of the
netlist and unloads. The prediction comes from the files of the tools:
  normal procedure   rising edge, then falling edge; --pair (chain_constraint.py)
  falling procedure  falling edge only, clock high; --fall (falling_capture.py cut)
A flop whose D the constrained cut ties off is not compared. A flop whose clock gate is closed keeps
its state and is not compared (the cut does not model clock gates).
--negative no-constraint compares the normal procedure with --cut (no falling-edge constraint).
--negative no-alias gives the falling procedure the normal load state of the falling flops.
Both must fail. Exit 0: all compared bits agree. Exit 1: a difference.

Doc: tm:ch:dft-architecture
"""

import argparse
import json
import random
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scan_shift_sim import (  # type: ignore[import-not-found]  # noqa: E402
    Evaluation,
    Netlist,
    analyse_mode,
    norm,
    read_liberty,
)

LOST = "cvt_lost_capture"


def assign(items: list[str]) -> dict[str, int]:
    """Parse name=value lists."""
    out = {}
    for item in ",".join(items).split(","):
        if item:
            key, val = item.rsplit("=", 1)
            out[norm(key)] = int(val)
    return out


class Cut:
    """A BLIF cut: inputs, outputs, latches and .names gates, evaluated on bit-parallel integers."""

    def __init__(self, path: str) -> None:
        self.inputs: list[str] = []
        self.latches: list[tuple[str, str]] = []
        self.gates: dict[str, tuple[list[str], list[tuple[str, str]]]] = {}
        cover: list[tuple[str, str]] = []
        text = Path(path).read_text(encoding="utf-8").replace("\\\n", " ")
        for line in text.split("\n"):
            t = line.split()
            if not t:
                continue
            if t[0] == ".inputs":
                self.inputs += t[1:]
            elif t[0] == ".latch":
                self.latches.append((t[1], t[2]))
            elif t[0] == ".names":
                cover = []
                self.gates[t[-1]] = (t[1:-1], cover)
            elif not t[0].startswith("."):
                cover.append((t[0], t[1]) if len(t) == 2 else ("", t[0]))

    def values(self, nets: list[str], fixed: dict[str, int], mask: int) -> list[int]:
        """Return the value of each net; `fixed` holds the inputs and the latch Q nets."""
        vals = dict(fixed)
        for root in nets:
            stack = [root]
            while stack:
                cur = stack[-1]
                if cur in vals:
                    stack.pop()
                    continue
                if cur not in self.gates:
                    raise SystemExit(f"cut: net {cur} has no driver and no value")
                ins, cover = self.gates[cur]
                need = [n for n in ins if n not in vals]
                if need:
                    stack.extend(need)
                    continue
                acc, polarity = 0, "1"
                for cube, polarity in cover:
                    term = mask
                    for n, c in zip(ins, cube):
                        if c != "-":
                            term &= vals[n] if c == "1" else ~vals[n]
                    acc |= term
                vals[cur] = (acc if polarity == "1" else ~acc) & mask
                stack.pop()
        return [vals[n] for n in nets]


class Chains:
    """Edge-accurate shift of the scan flops, many patterns at once."""

    def __init__(self, sce: dict, falling: dict, scd: dict, n_ports: int = 8) -> None:
        self.flops = [f for f, v in sce.items() if v]
        self.index = {f: i for i, f in enumerate(self.flops)}
        n = len(self.flops)
        self.src = np.zeros(n, dtype=np.int64)
        for f, i in self.index.items():
            kind, who, _odd = scd[f]
            self.src[i] = self.index[who] if kind == "flop" else n + int(who.split("[")[1][:-1])
        self.fall = np.array([falling[f] for f in self.flops], dtype=bool)
        self.n_ports = n_ports

    def edge(self, state: np.ndarray, falling: bool) -> None:
        """One clock edge: the flops of that edge take their scan data together."""
        sel = self.fall if falling else ~self.fall
        state[: len(self.flops)][sel] = state[self.src[sel]]

    def load(self, cycles: int, patterns: int, rng: random.Random) -> tuple[np.ndarray, np.ndarray]:
        """Shift random data. Return the state before the last falling edge and after it."""
        n = len(self.flops)
        state = np.zeros((n + self.n_ports, patterns), dtype=np.int8)
        gen = np.random.default_rng(rng.getrandbits(32))
        for t in range(cycles):
            state[n:] = gen.integers(0, 2, size=(self.n_ports, patterns), dtype=np.int8)
            self.edge(state, falling=False)
            if t == cycles - 1:
                before = state.copy()
            self.edge(state, falling=True)
        return before, state

    def unload(self, state: np.ndarray, outs: dict, cycles: int) -> dict[int, np.ndarray]:
        """Return the scan_out stream of each chain: the captured state first."""
        state = state.copy()
        state[len(self.flops) :] = 0
        seen = {}
        for k, (_kind, who, _odd) in outs.items():
            seen[k] = np.zeros((cycles, state.shape[1]), dtype=np.int8)
            seen[k][0] = state[self.index[who]]
        for t in range(1, cycles):
            self.edge(state, falling=False)
            self.edge(state, falling=True)
            for k, (_kind, who, _odd) in outs.items():
                seen[k][t] = state[self.index[who]]
        return seen


def bits(row: np.ndarray) -> int:
    """Pack a row of pattern bits into an integer, pattern p in bit p."""
    return int.from_bytes(np.packbits(row.astype(np.uint8), bitorder="little").tobytes(), "little")


class Capture:
    """One capture edge on the gates of the netlist."""

    def __init__(self, nl: Netlist, fixed: dict[str, int], clocks: list[str]) -> None:
        self.nl, self.fixed, self.clocks = nl, fixed, clocks
        self.flop_pins = {}
        self.latch_pins = {}
        for name, (typ, pins) in nl.cells.items():
            if "Q" in pins and ("CLK" in pins or "CLK_N" in pins):
                self.flop_pins[name] = pins
            elif typ.startswith("sky130_fd_sc_hd__dlxtp"):
                self.latch_pins[name] = pins

    def run(self, q: dict[str, int], start_high: bool, driven: dict[str, int]) -> dict:
        """Apply the edges of one cycle from the flop states `q`.

        Return {flop: (new value, "rise"|"fall"|None)}. start_high applies only the falling edge.
        """
        fixed = {**self.fixed, **driven}
        fixed.update({self.flop_pins[f]["Q"]: v for f, v in q.items()})
        low_clocks = {c: 0 for c in self.clocks}
        # a lock-up latch is open while the clock is low: it holds the data from before the rise
        opened = Evaluation(self.nl, {**fixed, **low_clocks})
        for pins in self.latch_pins.values():
            fixed[pins["Q"]] = opened.value(pins["D"])
        low = Evaluation(self.nl, {**fixed, **low_clocks})
        enables = low.gate_enables()
        high_fixed = {**fixed, **{c: 1 for c in self.clocks}}
        high = Evaluation(self.nl, high_fixed, enables)
        out: dict[str, tuple[int | None, str | None]] = {f: (v, None) for f, v in q.items()}
        edges: dict[str, str] = {}
        for f in q:
            pins = self.flop_pins[f]
            pin = "CLK" if "CLK" in pins else "CLK_N"
            wave = (low.value(pins[pin]), high.value(pins[pin]))
            inverted = pin == "CLK_N"
            if wave == (0, 1):
                edges[f] = "fall" if inverted else "rise"
            elif wave == (1, 0):
                edges[f] = "rise" if inverted else "fall"
        now: dict[str, int | None] = dict(q)
        for step, before in (("rise", low), ("fall", high)):
            if step == "rise" and start_high:
                continue
            if step == "fall" and not start_high:
                # after the rise: the clock is high and the rising-edge flops have their new values
                after = {**high_fixed}
                after.update({self.flop_pins[f]["Q"]: v for f, v in now.items()})
                before = Evaluation(self.nl, after, enables)
            taken: dict[str, int | None] = {}
            for f, e in edges.items():
                if e != step:
                    continue
                pins = self.flop_pins[f]
                reset = pins.get("RESET_B")
                if reset is not None and before.value(reset) == 0:
                    taken[f] = 0
                    continue
                scan_en = before.value(pins["SCE"]) if "SCE" in pins else 0
                data: int | None = before.value(pins["D"])
                taken[f] = data if not scan_en else None
            for f, v in taken.items():
                now[f] = v
                out[f] = (v, step)
        return out


def main(argv: list[str] | None = None) -> int:
    """Run both capture procedures and compare them with the cuts."""
    ap = argparse.ArgumentParser()
    ap.add_argument("netlist")
    ap.add_argument("--lib", required=True)
    ap.add_argument("--map", required=True)
    ap.add_argument("--exclusions", required=True)
    ap.add_argument("--tie1-qrx", required=True, help="the netlist_prep.py argument")
    ap.add_argument("--cut", required=True)
    ap.add_argument("--pair", required=True)
    ap.add_argument("--fall", required=True)
    ap.add_argument("--clock-port", action="append", required=True)
    ap.add_argument("--port-mode", action="append", required=True)
    ap.add_argument("--force-net", action="append", default=[])
    ap.add_argument("--patterns", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--negative", choices=("no-constraint", "no-alias"))
    a = ap.parse_args(argv)

    nl = Netlist(a.netlist, read_liberty(a.lib))
    plan = json.loads(Path(a.map).read_text(encoding="utf-8"))
    cuts = {"cut": Cut(a.cut), "pair": Cut(a.pair), "fall": Cut(a.fall)}
    ports = assign(a.port_mode)
    forced = assign(a.force_net)
    clocks = [norm(c) for c in a.clock_port]
    found, sce, falling, scd, outs = analyse_mode(
        nl, "shift", {**ports, "scan_en_i": 1}, forced, clocks, 8
    )
    if found:
        raise SystemExit("shift mode: " + "; ".join(found))
    chains = Chains(sce, falling, scd)
    rng = random.Random(a.seed)
    longest = max(len(c) for c in plan["chains"])
    before, after = chains.load(longest, a.patterns, rng)
    mask = (1 << a.patterns) - 1

    base = cuts["cut"]
    insts = [x["inst"] for x in plan["latches"]]
    if len(insts) != len(base.latches):
        raise SystemExit(f"map has {len(insts)} latches, the cut {len(base.latches)}")
    # the values of the cut inputs: the port mode where the netlist has a constant, random elsewhere
    inputs = {n: rng.getrandbits(a.patterns) for n in base.inputs}
    for name in inputs:
        if norm(name) in ports:
            inputs[name] = mask if ports[norm(name)] else 0
    net_of_input = input_nets(plan, base, nl)

    gate = Capture(nl, {}, clocks)
    constants = {gate.flop_pins[f]["Q"]: 0 for f in gate.flop_pins if f not in chains.index}
    constants.update(tied_flops(a.exclusions, a.tie1_qrx, gate))
    failed = 0
    for name, start_high, pred_key in (("normal", False, "pair"), ("falling", True, "fall")):
        if a.negative == "no-constraint" and name == "normal":
            pred_key = "cut"
        state = before if start_high and a.negative != "no-alias" else after
        pred = cuts[pred_key]
        fixed_in = {n: inputs[n] for n in base.inputs}
        for f, (_d, q_net) in zip(insts, base.latches):
            # the prediction reads the loaded state; the falling cut models the alias itself
            # an unscanned latch (not on a chain) is held 0 in the cut and unknown on the gates
            fixed_in[q_net] = bits(after[chains.index[f]]) if f in chains.index else 0
        d_nets = [d for d, _q in pred.latches]
        live = [j for j, d in enumerate(d_nets) if d != LOST]
        values = pred.values([d_nets[j] for j in live], fixed_in, mask)
        # a hold-masked flop has no capture in the cut (its D is tied), so it is not compared
        masked = {x["inst"] for x in plan["latches"] if x.get("masked")}
        expected = {insts[j]: v for j, v in zip(live, values) if insts[j] not in masked}
        stats = {"compared": 0, "differ": 0, "gated": 0, "unknown": 0}
        captured = state.copy()
        first: list[str] = []
        for p in range(a.patterns):
            q = {f: int(state[i, p]) for f, i in chains.index.items()}
            driven = dict(constants)
            driven.update(forced)
            driven.update({k: v for k, v in ports.items()})
            driven["scan_en_i"] = 0
            for n, net in net_of_input.items():
                driven[net] = inputs[n] >> p & 1
            result = gate.run(q, start_high, driven)
            for f, i in chains.index.items():
                val, edge = result[f]
                if val is not None:
                    captured[i, p] = val
                if f not in expected or (name == "falling" and edge != "fall"):
                    continue
                if edge is None:
                    stats["gated"] += 1
                elif val is None:
                    stats["unknown"] += 1
                else:
                    stats["compared"] += 1
                    if val != expected[f] >> p & 1:
                        stats["differ"] += 1
                        if len(first) < 5:
                            first.append(f"{f}/pattern{p}/{edge}")
        stream = chains.unload(captured, outs, longest)
        bad_unload = 0
        for k, chain in enumerate(plan["chains"]):
            if not chain:
                continue
            want = np.stack([captured[chains.index[f]] for f in reversed(chain)])
            bad_unload += int(np.count_nonzero(stream[k][: len(chain)] != want))
        fall_compared = sum(1 for f in expected if falling.get(f))
        print(
            f"{name}: {stats['compared']} bits compared, {stats['differ']} differ, "
            f"{stats['gated']} gated off, {stats['unknown']} unknown; "
            f"observed flops {len(expected)}, hold-masked left out {len(masked)} "
            f"({fall_compared} falling-edge); unload differences {bad_unload}"
            + (f"; first {first}" if first else "")
        )
        failed += stats["differ"] + bad_unload + int(stats["compared"] == 0)
    print("FAIL" if failed else "PASS")
    return 1 if failed else 0


def input_nets(plan: dict, base: Cut, nl: Netlist) -> dict[str, str]:
    """Return {cut input: netlist net} for the inputs that the netlist does not drive by a cell."""
    out = {}
    for name in base.inputs:
        net = norm(name)
        drv = nl.driver.get(net)
        if drv is None or nl.cells[drv[0]][0].startswith(("rv32i_cpu_top", "sky130_sram")):
            out[name] = net
    return out


def tied_flops(manifest: str, pattern: str, gate: Capture) -> dict[str, int]:
    """Q nets of the unscanned flops that netlist_prep.py ties to 1."""
    data = json.loads(Path(manifest).read_text(encoding="utf-8"))
    rx = re.compile(pattern)
    out = {p["Q"]: 1 for p in gate.flop_pins.values() if rx.search(p.get("Q", ""))}
    if len(out) != data["tied_one_flops"]:
        raise SystemExit(
            f"--tie1-qrx matches {len(out)} flops, the manifest ties {data['tied_one_flops']}"
        )
    return out


if __name__ == "__main__":
    sys.exit(main())
