#!/usr/bin/env python3
"""Flatten one macro netlist into the top netlist, for the scan replay of a flat (SoC + macro) cut.

usage: flatten_netlist.py TOP.v MACRO.v --out FLAT.v

The replay tools read one module and find a cell by its instance name.  Two modules can use the same names, so this tool gives
each macro instance and net the prefix `<instance>.`, as Yosys `flatten` does: the names then agree with the names in the cut.
A macro port bit takes the name of the parent net.  An `assign` in the macro stays an `assign`.
Both inputs are structural netlists as netlist_prep.py writes them.  Cell types, pins and connections do not change.

Doc: tm:ch:dft-architecture:1823-flat-atpg
"""

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from netlist_lib import norm  # noqa: E402

HEAD_RE = re.compile(r"^module\s+(\S+)\s*\(.*?\);", re.M | re.S)
PORT_RE = re.compile(r"^\s*(?:input|output)\s+(?:\[(\d+):(\d+)\]\s*)?([^;]+);[^\n]*\n?", re.M)
WIRE_RE = re.compile(r"^\s*wire\s+([^;\[]+|\\\S+\s);", re.M)
INST_RE = re.compile(r"^(\s*)(sky130_\w+)\s+(\\\S+\s|\w+)\s*\((.*?)\);", re.M | re.S)
ASSIGN_RE = re.compile(r"^\s*assign\s+(.+?)\s*=\s*(.+?)\s*;", re.M)
CONN_RE = re.compile(r"\.(\w+)\s*\(\s*(\{[^{}]*\}|\\\S+\s|[^(){}]*?)\s*\)", re.S)
LITERAL_RE = re.compile(r"^\d+'[bBhHdD]")


def split_concat(expr: str) -> List[str]:
    e = expr.strip()
    return [p.strip() for p in e.strip("{}").split(",")] if e.startswith("{") else [e]


def token(name: str) -> str:
    """Verilog text of a net or instance name; every name that is not a plain word or a bit select is escaped."""
    return name if re.fullmatch(r"\w+(\[\d+\])?", name) else f"\\{name} "


def port_nets(ports: List[tuple], conns: Dict[str, str]) -> Dict[str, str]:
    """Macro port bit -> text of the parent net."""
    out: Dict[str, str] = {}
    for msb, lsb, names in ports:
        for name in (n.strip() for n in names.split(",")):
            if name not in conns:
                raise SystemExit(f"macro port {name} is not connected")
            bits = [f"{name}[{i}]" for i in range(int(msb), int(lsb) - 1, -1)] if msb else [name]
            nets = split_concat(conns[name])
            if len(nets) != len(bits):
                raise SystemExit(f"macro port {name}: {len(bits)} bits but {len(nets)} nets")
            out.update({b: (n + " " if n.startswith("\\") else n) for b, n in zip(bits, nets)})
    return out


def flatten(top: str, macro: str) -> str:
    head = HEAD_RE.search(macro)
    if not head or len(HEAD_RE.findall(macro)) != 1:
        raise SystemExit("the macro netlist must hold one module")
    insts = re.findall(rf"^\s*{re.escape(head.group(1))}\s+(\\\S+\s|\w+)\s*\((.*?)\);", top, re.M | re.S)
    if len(insts) != 1:
        raise SystemExit(f"{len(insts)} instances of {head.group(1)} in the top netlist, expected 1")
    prefix = norm(insts[0][0]) + "."
    body = macro[head.end():macro.rindex("endmodule")]
    ports = port_nets(PORT_RE.findall(body), dict(CONN_RE.findall(insts[0][1])))
    bases = {p.split("[")[0] for p in ports}

    def net(expr: str) -> str:
        e = expr.strip()
        if not e or LITERAL_RE.match(e):
            return e
        n = norm(e)
        if n in ports:
            return ports[n]
        if n in bases and not e.startswith("\\"):
            raise SystemExit(f"whole-bus use of macro port {n} is not supported")
        return token(prefix + n)

    def conn(m: "re.Match[str]") -> str:
        e = m.group(2)
        nets = [net(p) for p in split_concat(e)]
        return f".{m.group(1)}(" + ("{" + ", ".join(nets) + "}" if e.startswith("{") else nets[0]) + ")"

    out: List[str] = []
    for w in WIRE_RE.findall(body):
        if norm(w) not in ports and norm(w) not in bases:
            out.append(f" wire {token(prefix + norm(w))};")
    cells = INST_RE.findall(body)
    for _, typ, inst, pins in cells:
        out.append(f" {typ} {token(prefix + norm(inst))} ({CONN_RE.sub(conn, pins)});")
    assigns = ASSIGN_RE.findall(body)
    out += [f" assign {net(d)} = {net(s)};" for d, s in assigns]
    left = len([s for s in PORT_RE.sub("", body).split(";") if s.strip()]) - len(WIRE_RE.findall(body)) - len(cells) - len(assigns)
    if left:
        raise SystemExit(f"{left} macro statements were not understood")
    new = re.sub(rf"^\s*{re.escape(head.group(1))}\s+(?:\\\S+\s|\w+)\s*\(.*?\);\n", "", top, count=1, flags=re.M | re.S)
    end = new.rindex("endmodule")
    return new[:end] + "\n".join(out) + "\n" + new[end:]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("top")
    ap.add_argument("macro")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    text = flatten(Path(a.top).read_text(errors="replace"), Path(a.macro).read_text(errors="replace"))
    Path(a.out).write_text(text)
    print(f"{len(INST_RE.findall(text))} cells")
    return 0


if __name__ == "__main__":
    sys.exit(main())
