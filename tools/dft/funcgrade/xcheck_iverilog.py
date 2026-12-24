#!/usr/bin/env python3
"""Second method: repeat fsim verdicts one fault at a time in Icarus Verilog with the PDK cell models.

usage: xcheck_iverilog.py --netlist FLAT.v --faults FAULTS.json --results RES --stim STIM --good GOOD
                          --work DIR --cells PRIMITIVES.v CELLS.v --srams MODEL.v... [--per-verdict 30]

The faulted pins of the sampled faults get a selectable stuck-at mux (+F=k); the netlist is compiled once. The
testbench replays the stimulus of fsim and prints the outputs at every strobe. A detection needs a strobe where
the fsim good value is known and the faulty value is known and different.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import model


def vname(name: str) -> str:
    """Escaped Verilog identifier, with the bit select of a port bit left outside."""
    return name if re.fullmatch(r"[A-Za-z_]\w*(\[\d+\])?", name) else f"\\{name} "


def instrument(netlist: Path, faults: list[dict[str, Any]], out: Path) -> None:
    """Copy the netlist without physical-only cells, with a fault mux at every listed pin."""
    by_inst: dict[str, list[tuple[int, str, int]]] = {}
    for k, f in enumerate(faults):
        by_inst.setdefault(f["inst"], []).append((k, f["pin"], f["stuck"]))
    done: set[int] = set()
    with out.open("w") as fh:
        for st in model.statements(netlist):
            word = st.split(None, 1)[0] if st else ""
            if word.startswith("sky130_"):
                if any(s in word for s in model.SKIP):
                    continue
                m = re.match(r"(\w+)\s+(\\\S+|[\w$]+)\s*\(", st)
                assert m
                for k, pin, stuck in by_inst.get(model.ident(m[2]), []):
                    hit = re.search(rf"\.{pin}\(\s*((?:\\\S+\s*)|[^()]*?)\s*\)", st)
                    assert hit, (k, pin, st[:200])
                    net, mux = hit[1].strip(), f"fz_{k}"
                    net = net + " " if net.startswith("\\") else net
                    is_out = pin in ("X", "Y", "Q", "Q_N", "HI", "LO", "GCLK")
                    fh.write(f"wire {mux};\n")
                    pick = f"(tb.f == {k}) ? 1'b{stuck} : "
                    if is_out:
                        fh.write(f"wire {mux}_r;\nassign {mux} = {pick}{mux}_r;\n")
                        if net:
                            fh.write(f"assign {net} = {mux};\n")
                        new = f".{pin}({mux}_r)"
                    else:
                        fh.write(f"assign {mux} = {pick}{net or chr(49) + chr(39) + 'bz'};\n")
                        new = f".{pin}({mux})"
                    st = st[: hit.start()] + new + st[hit.end() :]
                    done.add(k)
            fh.write(st + "\n")
    assert len(done) == len(faults), "fault not placed"


def testbench(inputs: list[str], outputs: list[str], all_in: list[str], all_out: list[str]) -> str:
    def vector(names: list[str]) -> str:
        return ", ".join(vname(n) for n in names)

    buses: dict[str, int] = {}
    for n in all_in + all_out:
        m = re.fullmatch(r"(.*)\[(\d+)\]", n)
        base, width = (m[1], int(m[2]) + 1) if m else (n, 0)
        buses[base] = max(buses.get(base, 0), width)
    in_base = {n.split("[")[0] for n in all_in}
    lines = ["`timescale 1ns/1ps", "module tb;"]
    for base, width in buses.items():
        kind = "reg" if base in in_base else "wire"
        lines.append(f"  {kind} {f'[{width - 1}:0] ' if width else ''}{base};")
    lines.append(f"  soc_top dut ({', '.join(f'.{b}({b})' for b in buses)});")
    lines += ["  integer f, fd, code, strobe, n, i, idx, val, stop, t;", "  reg [8*512:1] path;"]
    lines.append("  initial begin")
    lines.append('    if (!$value$plusargs("F=%d", f)) f = -1;')
    lines.append('    if (!$value$plusargs("STOP=%d", stop)) stop = 1 << 30;')
    lines.append('    code = $value$plusargs("STIM=%s", path); fd = $fopen(path, "r"); t = 0;')
    lines.append('    while ($fscanf(fd, "%d %d", strobe, n) == 2 && t <= stop) begin')
    lines.append('      for (i = 0; i < n; i = i + 1) begin code = $fscanf(fd, "%d %d", idx, val);')
    lines.append("        case (idx)")
    lines += [f"          {k}: {vname(name)} = val;" for k, name in enumerate(inputs)]
    lines.append("        endcase")
    lines.append("      end")
    lines.append("      #100;")
    lines.append(f'      if (strobe) $display("S %0d %b", t, {{{vector(outputs)}}});')
    lines.append("      t = t + 1;")
    lines.append("    end")
    lines.append("    $finish;")
    lines.append("  end")
    lines.append("endmodule")
    return "\n".join(lines) + "\n"


def first_difference(good: dict[int, str], log: str, outputs: list[str]) -> int:
    """Strobe step of the first hard detection in a simulator log, or -1."""
    tdo, oe = (outputs.index(n) if n in outputs else -1 for n in ("tdo_o", "tdo_oe_o"))
    for line in log.splitlines():
        if not line.startswith("S "):
            continue
        _, step, bits = line.split()
        ref = good[int(step)]
        for o, (g, v) in enumerate(zip(ref, bits)):
            if g in "01" and v in "01" and g != v:
                if o == tdo and not (ref[oe] == "1" and bits[oe] == "1"):
                    continue
                return int(step)
    return -1


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("netlist", "faults", "results", "stim", "good", "work"):
        ap.add_argument(f"--{name}", type=Path, required=True)
    ap.add_argument("--cells", type=Path, nargs="+", required=True)
    ap.add_argument("--srams", type=Path, nargs="+", required=True)
    ap.add_argument("--iverilog", default="iverilog")
    ap.add_argument("--per-verdict", type=int, default=30)
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)

    faults = json.loads(args.faults.read_text())
    verdicts = {int(a): int(b) for a, b, _ in (x.split() for x in args.results.read_text().splitlines())}
    rng = random.Random(7)
    hit = rng.sample(sorted(k for k, t in verdicts.items() if t >= 0), args.per_verdict)
    miss = rng.sample(sorted(k for k, t in verdicts.items() if t < 0), args.per_verdict)
    picked = hit + miss
    instrument(args.netlist, [faults[k] for k in picked], args.work / "dut.v")

    good_lines = args.good.read_text().splitlines()
    outputs = good_lines[0].split()
    good = {int(t): bits for t, bits in (x.split() for x in good_lines[1:])}
    netlist = model.Netlist(args.netlist)
    inputs = netlist.inputs
    (args.work / "tb.v").write_text(testbench(inputs, outputs, netlist.inputs, netlist.outputs))
    with (args.work / "stim.txt").open("w") as fh:
        for line in args.stim.read_text().splitlines():
            flag, *rest = line.split()
            pairs = [f"{inputs.index(n)} {v}" for n, v in zip(rest[::2], rest[1::2])]
            fh.write(" ".join([flag, str(len(pairs))] + pairs) + "\n")
    srams = []
    for path in args.srams:
        copy = args.work / path.name
        copy.write_text(re.sub(r"(VERBOSE\s*=\s*)1", r"\g<1>0", path.read_text()))
        srams.append(str(copy))
    vvp = args.work / "sim.vvp"
    cmd = [args.iverilog, "-g2012", "-DFUNCTIONAL", "-DUNIT_DELAY=#1", "-o", str(vvp), "-s", "tb"]
    cmd += [str(p) for p in args.cells] + srams + [str(args.work / "dut.v"), str(args.work / "tb.v")]
    subprocess.run(cmd, check=True)
    runner = str(Path(args.iverilog).with_name("vvp")) if "/" in args.iverilog else "vvp"

    def run(k: int, fid: int) -> tuple[int, int, int]:
        stop = verdicts[fid] if fid >= 0 and verdicts[fid] >= 0 else 1 << 30
        plus = [f"+STIM={args.work / 'stim.txt'}", f"+F={k}", f"+STOP={stop}"]
        log = subprocess.run([runner, "-n", str(vvp)] + plus, capture_output=True, text=True, check=True).stdout
        assert log.count("\nS ") > 0 or log.startswith("S "), log[:500]
        return fid, verdicts.get(fid, -1), first_difference(good, log, outputs)

    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(run, [-1] + list(range(len(picked))), [-1] + picked))
    (args.work / "xcheck.json").write_text(json.dumps(rows))
    agree = sum((a >= 0) == (b >= 0) for _, a, b in rows[1:])
    same_step = sum(a == b for _, a, b in rows[1:] if a >= 0)
    print(f"good machine: {'no difference' if rows[0][2] < 0 else f'DIFFERS at step {rows[0][2]}'}")
    print(f"detections {len(hit)} non-detections {len(miss)}: verdict agrees {agree}/{len(picked)}, "
          f"same first step {same_step}/{len(hit)}")
    for fid, a, b in rows[1:]:
        if (a >= 0) != (b >= 0):
            print("  disagree", fid, faults[fid]["inst"], faults[fid]["pin"], faults[fid]["stuck"], "fsim", a, "iverilog", b)


if __name__ == "__main__":
    main()
