#!/usr/bin/env python3
"""Constrain a cell-pin cut to what scan chains with falling-edge flops can do.

usage: chain_constraint.py --cut cut.blif --netlist NETLIST.v --map map.json --out cut_pair.blif
                           [--inst-prefix u_cpu.] [--patterns in.test --patterns-out out.test]

A falling-edge flop that follows a rising-edge flop in a chain holds the same bit as that flop after each shift cycle, so
the pair is one shift position: the follower's Q is wired to the leader's Q, and the leader's capture is lost (the follower
overwrites it).  A falling-edge capture is exact only when its data cone holds falling-edge flops only; every other
falling-edge capture is lost too.  A lost latch D is tied off, so no fault counts as observed there.

The netlist is one module that holds the chains (flatten_netlist.py output, or a macro netlist).  map.json is the output of
pattern_map.py; --inst-prefix is put in front of a flop name of the cut to get its name in the netlist and in map.json.
--patterns rewrites a pattern file of the unconstrained cut so that each follower takes the value of its leader.

Doc: tm:ch:dft-architecture:1822-cpu-rung
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from netlist_lib import BUF_RE, CLOCK_PINS, INV_RE, Cell, read_cells  # noqa: E402
from pattern_map import Blif, latch_instance, parse_blif  # noqa: E402

LOST = "cvt_lost_capture"


def falling_edge(cells: Dict[str, Cell], flops: Iterable[str]) -> Set[str]:
    """Flops whose clock pin sees an odd number of inversions, the flop's own CLK_N pin included."""
    driver = {n: i for i, c in cells.items() for p, n in c.pins.items() if p in ("X", "Y", "Q")}
    out = set()
    for inst in flops:
        pins = cells[inst].pins
        pin = next((p for p in CLOCK_PINS if p in pins), None)
        if pin is None:
            raise SystemExit(f"{inst}: no clock pin")
        net, odd = pins[pin], pin.endswith("_N")
        while net in driver:
            c = cells[driver[net]]
            if INV_RE.match(c.typ):
                odd = not odd
            elif not BUF_RE.match(c.typ):
                break
            net = c.pins["A"]
        if odd:
            out.add(inst)
    return out


def pairs_of(chains: Sequence[Sequence[str]], falling: Set[str]) -> Dict[str, str]:
    """follower -> leader: a falling-edge flop directly behind a rising-edge flop."""
    return {ch[p]: ch[p - 1] for ch in chains for p in range(1, len(ch)) if ch[p] in falling and ch[p - 1] not in falling}


def flop_cone(net: str, gates: Dict[str, List[str]], q_of: Dict[str, str]) -> Set[str]:
    """Flops whose Q reaches `net` in capture: the scan-data pins are left out (scan_en is 0)."""
    seen: Set[str] = set()
    stack, out = [net], set()
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        if n.endswith(".cvtpin_SCD"):
            continue
        if n in q_of:
            out.add(q_of[n])
        else:
            stack.extend(gates.get(n, ()))
    return out


def constrain(text: str, blif: Blif, names: Sequence[str], falling: Set[str], pairs: Dict[str, str]) -> Tuple[str, Dict]:
    """The constrained cut.  `names[j]` is the flop of latch j of `blif`."""
    index = {n: j for j, n in enumerate(names)}
    absent = sorted((falling | set(pairs.values())) - set(index))
    if absent:
        raise SystemExit(f"{len(absent)} flops of the chains are not latches of the cut, e.g. {absent[:3]}")
    gates = {t[-1]: t[1:-1] for t in (ln.split() for ln in text.split("\n") if ln.startswith(".names"))}
    q_of = {q: names[j] for j, (_, q) in enumerate(blif.latches)}
    exact = {r for r in falling if flop_cone(blif.latches[index[r]][0], gates, q_of) <= falling}
    lost = set(pairs.values()) | (falling - exact)
    lost_latches = {blif.latches[index[x]] for x in lost}
    follow = {blif.latches[index[r]]: blif.latches[index[w]][1] for r, w in pairs.items()}
    out: List[str] = []
    masked = followers = 0
    for ln in text.split("\n"):
        t = ln.split()
        if t[:1] == [".latch"]:
            key = (t[1], t[2])
            if key in lost_latches:
                t[1] = LOST
                masked += 1
            if key in follow:
                out += [f".names {follow[key]} {key[1]}", "1 1"]
                t[2] = f"cvt_follow_{followers}"
                followers += 1
            ln = " ".join(t)
        elif t[:1] == [".end"]:
            out.append(f".names {LOST}")
        out.append(ln)
    info = {"falling": len(falling), "pairs": len(pairs), "exact_falling_captures": len(exact), "lost_captures": masked,
            "followers": followers}
    return "\n".join(out), info


def follow_patterns(text: str, n_inputs: int, names: Sequence[str], pairs: Dict[str, str]) -> Tuple[str, int, int]:
    """(patterns with each follower bit equal to its leader bit, patterns, patterns that were already so)."""
    index = {n: n_inputs + j for j, n in enumerate(names)}
    swaps = [(index[r], index[w]) for r, w in pairs.items()]
    out, total, same = [], 0, 0
    for ln in text.split("\n"):
        if not ln or ln.startswith("*"):
            continue
        key, bits = ln.split(": ")
        s = list(bits.strip())
        total += 1
        same += all(s[r] == s[w] for r, w in swaps)
        for r, w in swaps:
            s[r] = s[w]
        out.append(f"{key}: {''.join(s)}")
    return "\n".join(out) + "\n", total, same


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut", required=True)
    ap.add_argument("--netlist", required=True)
    ap.add_argument("--map", required=True, help="map.json of pattern_map.py: its chains")
    ap.add_argument("--out", required=True)
    ap.add_argument("--inst-prefix", default="")
    ap.add_argument("--patterns")
    ap.add_argument("--patterns-out")
    a = ap.parse_args(argv)
    if bool(a.patterns) != bool(a.patterns_out):
        ap.error("--patterns and --patterns-out go together")
    cells = read_cells(a.netlist)
    chains = json.loads(Path(a.map).read_text())["chains"]
    text = Path(a.cut).read_text()
    blif = parse_blif(text.split("\n"))
    names = [a.inst_prefix + (latch_instance(q, blif.qgates) or "?") for _, q in blif.latches]
    falling = falling_edge(cells, (f for ch in chains for f in ch))
    pairs = pairs_of(chains, falling)
    new, info = constrain(text, blif, names, falling, pairs)
    Path(a.out).write_text(new)
    if a.patterns:
        pats, total, same = follow_patterns(Path(a.patterns).read_text(), len(blif.inputs), names, pairs)
        Path(a.patterns_out).write_text(pats)
        info.update(patterns=total, patterns_already_consistent=same)
    print(json.dumps(info))
    return 0


if __name__ == "__main__":
    sys.exit(main())
