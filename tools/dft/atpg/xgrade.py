#!/usr/bin/env python3
"""3-valued stuck-at grade of a pattern file on a scan cut, with the SRAM read data unknown.

usage: xgrade.py --cut cut.blif --sites cut_sites.txt --patterns P.test --out status.txt
                 [--unknown REGEX | --free-read-data] [--work-dir DIR] [--cxx g++]

The inputs of the cut whose name matches --unknown are unknown (X) in each pattern, whatever the
pattern bit says.  A fault is detected only if an observed net (a primary output or a latch D that
is not tied off) has a known value that the fault inverts.  The status file has one line `k D|N` per
fault, in the order of the --fault-report of Quaigh: fault 2s+v is the site s of --sites stuck at v.
The grader is xgrade.cpp, built on first use.

Doc: tm:ch:dft-architecture:21-coverage-goal-decision-8-a-goal-not-a-commitment-a
"""

import argparse
import re
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain_constraint import LOST  # noqa: E402

SOURCE = Path(__file__).resolve().parent / "xgrade.cpp"
SRAM_DOUT = r"^(?=.*sram).*\.dout"


class Cut(NamedTuple):
    """A combinational cut."""

    inputs: list[str]  # primary inputs, then the latch Q nets: the bit order of a pattern
    observed: list[str]  # primary outputs, then the latch D nets that are not tied off
    gates: dict[str, tuple[list[str], list[list[str]]]]  # output net -> (input nets, cover rows)


def parse_cut(text: str) -> Cut:
    """Inputs, observed nets and gates of a BLIF cut."""
    lines = text.replace("\\\n", " ").split("\n")
    pis: list[str] = []
    outs: list[str] = []
    latches: list[list[str]] = []
    gates: dict[str, tuple[list[str], list[list[str]]]] = {}
    rows: list[list[str]] | None = None
    for ln in lines:
        t = ln.split()
        if t and not t[0].startswith((".", "#")) and rows is not None:
            rows.append(t)
            continue
        rows = None
        if t[:1] == [".names"]:
            rows = []
            gates[t[-1]] = (t[1:-1], rows)
        elif t[:1] == [".inputs"]:
            pis += t[1:]
        elif t[:1] == [".outputs"]:
            outs += t[1:]
        elif t[:1] == [".latch"]:
            latches.append(t[1:3])
    inputs = pis + [q for _, q in latches]
    driven = set(inputs) | set(gates)
    observed = [n for n in outs if n in driven] + [d for d, _ in latches if d != LOST]
    return Cut(inputs, observed, gates)


def topological(cut: Cut) -> list[str]:
    """Gate outputs in topological order.  A loop or a net without a driver is an input error."""
    done, active, order = set(cut.inputs), set(), []
    for root in cut.gates:
        stack = [root]
        while stack:
            net = stack[-1]
            if net in done:
                stack.pop()
                continue
            if net not in cut.gates:
                raise SystemExit(f"{net}: no driver in the cut")
            waiting = [n for n in cut.gates[net][0] if n not in done]
            if not waiting:
                done.add(net)
                order.append(net)
                stack.pop()
                continue
            active.add(net)
            loop = [n for n in waiting if n in active]
            if loop:
                raise SystemExit(f"{loop[0]}: combinational loop in the cut")
            stack += waiting
    return order


def gate_text(out: int, inputs: Sequence[int], rows: Sequence[Sequence[str]]) -> str:
    """One gate record of the net file."""
    value = rows[0][-1] if rows else "1"
    cubes = [r[0] if inputs else "-" for r in rows]
    return " ".join(map(str, [out, len(inputs), *inputs, value, len(cubes), *cubes]))


def net_text(cut: Cut, sites: Sequence[str], unknown: str | None) -> str:
    """The input file of xgrade.cpp."""
    order = topological(cut)
    ids = {n: i for i, n in enumerate(cut.inputs + order)}
    absent = [n for n in [*sites, *cut.observed] if n not in ids]
    if absent:
        raise SystemExit(
            f"{len(absent)} sites or observed nets are not nets of the cut, e.g. {absent[:3]}"
        )
    xs = [ids[n] for n in cut.inputs if unknown and re.search(unknown, n)]
    if unknown and not xs:
        raise SystemExit(
            f"no input of the cut matches {unknown!r}: give --unknown, or --free-read-data"
        )

    def listed(values: Sequence[int]) -> str:
        """A count followed by the values."""
        return " ".join(map(str, [len(values), *values]))

    out = [str(len(ids)), listed([ids[n] for n in cut.inputs]), listed(xs), str(len(order))]
    out += [gate_text(ids[n], [ids[a] for a in cut.gates[n][0]], cut.gates[n][1]) for n in order]
    out += [listed([ids[n] for n in cut.observed]), listed([ids[n] for n in sites])]
    return "\n".join(out) + "\n"


def build(work: Path, cxx: str) -> Path:
    """The grader binary in `work`, rebuilt when the source is newer."""
    exe = work / "xgrade"
    if not exe.exists() or exe.stat().st_mtime < SOURCE.stat().st_mtime:
        work.mkdir(parents=True, exist_ok=True)
        subprocess.run([cxx, "-O2", "-std=c++17", "-Wall", "-o", str(exe), str(SOURCE)], check=True)
    return exe


def grade(a: argparse.Namespace, work: Path) -> int:
    """Build the grader and run it on one pattern file."""
    cut = parse_cut(Path(a.cut).read_text(encoding="utf-8"))
    unknown = None if a.free_read_data else a.unknown
    net = work / (Path(a.out).name + ".net")
    exe = build(work, a.cxx)
    net.write_text(
        net_text(cut, Path(a.sites).read_text(encoding="utf-8").split(), unknown), encoding="utf-8"
    )
    try:
        return subprocess.run([str(exe), str(net), a.patterns, a.out], check=False).returncode
    finally:
        net.unlink()


def main(argv=None) -> int:
    """Entry point."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut", required=True)
    ap.add_argument("--sites", required=True, help="cut_sites.txt of mk_cut.py --cellpin")
    ap.add_argument("--patterns", required=True, help="Quaigh .test file")
    ap.add_argument("--out", required=True)
    group = ap.add_mutually_exclusive_group()
    group.add_argument(
        "--unknown", default=SRAM_DOUT, help="regex of the inputs that are X (default: SRAM dout)"
    )
    group.add_argument(
        "--free-read-data",
        action="store_true",
        help="no unknown input: the pattern sets the read data",
    )
    ap.add_argument("--work-dir", help="keeps the built grader; default: a temporary directory")
    ap.add_argument("--cxx", default="g++")
    a = ap.parse_args(argv)
    if a.work_dir:
        Path(a.work_dir).mkdir(parents=True, exist_ok=True)
        return grade(a, Path(a.work_dir))
    with tempfile.TemporaryDirectory() as tmp:
        return grade(a, Path(tmp))


if __name__ == "__main__":
    sys.exit(main())
