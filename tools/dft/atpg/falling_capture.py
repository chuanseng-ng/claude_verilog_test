#!/usr/bin/env python3
"""Second capture procedure for scan chains with falling-edge flops at their heads.

The cut of that procedure, and the joined status of the two procedures.

usage: falling_capture.py cut --cut cut.blif --netlist N.v --map map.json --out cut_fall.blif
       falling_capture.py join --atpg atpg.status --normal g.status [...]
                               [--falling f.status [...]] --out joined.status

Procedure: the clock stops high after the last rising shift edge, scan_en_i goes to 0 and only the
falling edge is applied.  The falling-edge flops capture, the rising-edge flops keep the loaded
state.  scan_en_i goes to 1 with the clock low, then the chains unload.  A falling-edge flop at
chain position p still holds the loaded bit of position p+1.

`cut` takes the unconstrained scan cut (not the output of chain_constraint.py).  In its output only
the falling-edge flops are observed: no primary output and no black-box input pin.  Inputs and
latches keep their order, so a pattern file of the normal cut fits.  `join` writes one status file
for coverage_split.py: a fault is detected if a grade of either procedure detects it.  Without a
detection it keeps the ATPG code, and an ATPG `D` that no grade confirms becomes `N`.

Doc: tm:ch:dft-architecture:21-coverage-goal-decision-8-a-goal-not-a-commitment-a
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain_constraint import LOST, falling_edge  # noqa: E402
from netlist_lib import read_cells  # noqa: E402

PREV = "__prev"
CODES = {"D", "U", "R", "N"}


def head_aliases(chains: Sequence[Sequence[str]], falling: set[str]) -> dict[str, str]:
    """falling-edge flop -> the flop behind it, whose loaded bit it holds at the capture."""
    alias: dict[str, str] = {}
    for k, chain in enumerate(chains):
        pos = [p for p, f in enumerate(chain) if f in falling]
        if pos != list(range(len(pos))):
            raise SystemExit(
                f"chain {k}: falling-edge flops are not at the chain head, positions {pos[:8]}"
            )
        if pos and len(pos) == len(chain):
            raise SystemExit(f"chain {k}: no rising-edge flop behind the falling-edge flops")
        alias.update({chain[p]: chain[p + 1] for p in pos})
    if not alias:
        raise SystemExit("no falling-edge flop in the chains: this procedure observes nothing")
    return alias


def latch_nets(lines: Sequence[str], insts: Sequence[str], alias: dict[str, str]) -> dict[str, str]:
    """Falling-edge Q net -> Q net of the flop behind it.  `insts[j]` is the flop of latch j."""
    latches = [ln.split() for ln in lines if ln.startswith(".latch")]
    if len(latches) != len(insts):
        raise SystemExit(f"the cut has {len(latches)} latches, the map has {len(insts)}")
    q_of = {inst: t[2] for inst, t in zip(insts, latches)}
    absent = sorted((set(alias) | set(alias.values())) - set(q_of))
    if absent:
        raise SystemExit(
            f"{len(absent)} flops of the chains are not latches of the cut, e.g. {absent[:3]}"
        )
    return {q_of[f]: q_of[behind] for f, behind in alias.items()}


def rewrite_line(line: str, prev: dict[str, str], observed: bool) -> str:
    """One cut line: gates read the previous state, only observed latches keep their D."""
    t = line.split()
    if t[:1] == [".names"]:
        if t[-1] in prev:
            raise SystemExit(
                f"{t[-1]}: the Q net of a flop is driven by a gate (a constrained cut?)"
            )
        return " ".join([t[0]] + [n + PREV if n in prev else n for n in t[1:-1]] + [t[-1]])
    if t[:1] == [".outputs"]:
        return ".outputs"
    if t[:1] == [".latch"]:
        t[1] = (t[1] + PREV if t[1] in prev else t[1]) if observed else LOST
        return " ".join(t)
    return line


def observed_cone(lines: Sequence[str]) -> set[str]:
    """Nets in the fan-in of the latch D nets that are observed."""
    gates = {t[-1]: t[1:-1] for t in (ln.split() for ln in lines if ln.startswith(".names"))}
    stack = [ln.split()[1] for ln in lines if ln.startswith(".latch") and ln.split()[1] != LOST]
    seen: set[str] = set()
    while stack:
        net = stack.pop()
        if net not in seen:
            seen.add(net)
            stack.extend(gates.get(net, ()))
    return seen


def falling_cut(
    text: str, insts: Sequence[str], alias: dict[str, str], clocks: Sequence[str]
) -> tuple[str, dict]:
    """The cut of the falling procedure and its counts."""
    lines = text.replace("\\\n", " ").split("\n")
    prev = latch_nets(lines, insts, alias)
    order = iter(insts)
    new = [rewrite_line(ln, prev, ln.startswith(".latch") and next(order) in alias) for ln in lines]
    extra = [x for q, behind in prev.items() for x in (f".names {behind} {q}{PREV}", "1 1")]
    if not any(ln.split()[:1] == [".names"] and ln.split()[-1] == LOST for ln in new):
        extra.append(f".names {LOST}")
    first = next((i for i, ln in enumerate(new) if ln.startswith((".names", ".end"))), len(new))
    new[first:first] = extra
    used = sorted(set(clocks) & observed_cone(new))
    if used:
        raise SystemExit(
            f"a captured D depends on the clock {used}: the cut does not model the stopped clock"
        )
    return "\n".join(new), {"latches": len(insts), "observed_latches": len(alias)}


def run_cut(a: argparse.Namespace) -> dict:
    """The cut subcommand."""
    plan = json.loads(Path(a.map).read_text(encoding="utf-8"))
    try:
        chains, insts = plan["chains"], [x["inst"] for x in plan["latches"]]
    except (KeyError, TypeError) as err:
        raise SystemExit(f"{a.map}: no chains or latches entry ({err})") from err
    cells = read_cells(a.netlist)
    flops = [f for chain in chains for f in chain]
    unknown = [f for f in flops if f not in cells]
    if unknown:
        raise SystemExit(
            f"{len(unknown)} flops of the chains are not in {a.netlist}, e.g. {unknown[:3]}"
        )
    alias = head_aliases(chains, falling_edge(cells, flops))
    text, info = falling_cut(
        Path(a.cut).read_text(encoding="utf-8"), insts, alias, a.clock or ["clk_i"]
    )
    Path(a.out).write_text(text, encoding="utf-8")
    return info


def read_status(path: str) -> list[str]:
    """Status file lines `k S` -> codes by fault index; each index 0..n-1 exactly once."""
    codes: dict[int, str] = {}
    for ln in Path(path).read_text(encoding="utf-8").split("\n"):
        f = ln.split()
        if not f:
            continue
        if len(f) != 2 or not f[0].isdigit() or f[1] not in CODES or int(f[0]) in codes:
            raise SystemExit(f"{path}: bad or repeated status line {ln!r}")
        codes[int(f[0])] = f[1]
    if not codes or sorted(codes) != list(range(len(codes))):
        raise SystemExit(f"{path}: fault indices are not 0..n-1")
    return [codes[k] for k in range(len(codes))]


def join(
    atpg: Sequence[str], normal: Sequence[Sequence[str]], falling: Sequence[Sequence[str]]
) -> tuple[list[str], dict]:
    """(joined codes, detection counts).  All lists are indexed by the same fault list."""
    sizes = [len(x) for x in [atpg, *normal, *falling]]
    if len(set(sizes)) != 1:
        raise SystemExit(f"status files of different length: {sizes}")
    by_normal = [any(g[k] == "D" for g in normal) for k in range(len(atpg))]
    by_falling = [any(g[k] == "D" for g in falling) for k in range(len(atpg))]
    codes = [
        "D" if n or f else ("N" if c == "D" else c) for c, n, f in zip(atpg, by_normal, by_falling)
    ]
    info = {
        "faults": len(codes),
        "detected": codes.count("D"),
        "normal": sum(by_normal),
        "falling_only": sum(f and not n for n, f in zip(by_normal, by_falling)),
    }
    return codes, info


def run_join(a: argparse.Namespace) -> dict:
    """The join subcommand."""
    normal = [read_status(p) for p in a.normal]
    codes, info = join(read_status(a.atpg), normal, [read_status(p) for p in a.falling])
    Path(a.out).write_text("".join(f"{k} {c}\n" for k, c in enumerate(codes)), encoding="utf-8")
    return info


def parser() -> argparse.ArgumentParser:
    """Command line."""
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    cut = sub.add_parser("cut")
    cut.add_argument("--cut", required=True)
    cut.add_argument("--netlist", required=True)
    cut.add_argument(
        "--map", required=True, help="map.json of pattern_map.py: its chains and latches"
    )
    cut.add_argument("--clock", action="append", help="clock input of the cut (default clk_i)")
    cut.add_argument("--out", required=True)
    cut.set_defaults(run=run_cut)
    j = sub.add_parser("join")
    j.add_argument(
        "--atpg", required=True, help="ATPG status: gives the code of an undetected fault"
    )
    j.add_argument(
        "--normal", nargs="+", required=True, help="3-valued grades of the normal procedure"
    )
    j.add_argument(
        "--falling", nargs="+", default=[], help="3-valued grades of the falling procedure"
    )
    j.add_argument("--out", required=True)
    j.set_defaults(run=run_join)
    return ap


def main(argv=None) -> int:
    """Entry point."""
    a = parser().parse_args(argv)
    print(json.dumps(a.run(a)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
