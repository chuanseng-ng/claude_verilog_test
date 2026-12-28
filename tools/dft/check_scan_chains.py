#!/usr/bin/env python3
"""Structural scan-chain connectivity check on a gate-level Verilog netlist (bead j41m.8, DFT Stage 2).

usage: check_scan_chains.py NETLIST [--in-fmt 'scan_in_i[%d]'] [--out-fmt 'scan_out_o[%d]'] [--chains N]
           [--en-net NET] [--out-gate-net NET] [--expect-chains N] [--expect-unscanned N] [--expect-length L,L,...] [--json OUT]
           [--seg-sel-port PORT --seg-en-net NET [--seg-chain K] [--jtag-clock-mux LEG0,LEG1] [--expect-jtag-flops N]]

Works on the netlist written by CVT.ScanInsert AND on later stages (placed, post-CTS, post-route, fill): hold buffers and
repair buffers that the flow puts between a flop Q and the next SCD pin are traced through (buf/dlygate/clkbuf, input A).

Checks (exit 1 on any failure, 0 only if all pass):
  1. every scan flop (sky130_fd_sc_hd__sdf*) has its SCD driven, through buffers only, by exactly one flop Q or one
     scan-in port, and every flop Q / scan-in port feeds at most one SCD (a chain, never a tree);
  2. walking from scan_in_i[k] reaches scan_out_o[k]'s driver for every chain that has an input load;
  3. every scan flop is on exactly one chain (no orphans, no loops);
  4. every SCE pin traces back (through buffers) to ONE root net (--en-net names it);
  4b. with --out-gate-net NET (SoC, bead j41m.17): every scan_out_o[n] is driven by an AND2 (sky130 and2_*) whose one input
      traces, through buffers only, to the chain's last flop Q and whose other input traces, through buffers only, to the net
      NET (the crypto wipe-done net).  A buffer, or any other driver, in place of the AND is an error.
  4c. no falling-edge flop directly follows a rising-edge flop.  The two flops of such a pair hold the same bit after each
      shift cycle, so the chain acts one position shorter and ATPG cannot load them separately.  --allow-edge-hops N accepts
      exactly N of them (a macro that is already hardened).
  5. optional: chain count, per-chain lengths, number of flops that are NOT scan cells (--expect-unscanned).
  6. with --seg-sel-port (SoC: the JTAG flops are spliced into one chain). A JTAG flop is a scan flop whose clock comes,
     through buffers and inverters, from a mux2 with its select on PORT and its legs on the two --jtag-clock-mux ports.
     The walks of checks 1 to 4 pass a mux2 whose select is PORT. With PORT = 1 (leg A1): the JTAG flops are all on chain
     --seg-chain, the falling ones first, then the other flops, then the rising ones. With PORT = 0 (leg A0), traced back
     from scan_out: every chain reaches its scan_in, and no JTAG flop is on a chain. The SE of every JTAG flop is
     AND2(--seg-en-net, PORT); the SE of every other flop is the one root of check 4.
Prints chain lengths and the unscanned-flop count so a run record can quote them.
"""
import argparse
import json
import re
import sys
from collections import defaultdict

CELL_RE = re.compile(r"\n\s*(sky130_fd_sc_hd__\w+)\s+(\\?\S+)\s*\((.*?)\);", re.S)
PIN_RE = re.compile(r"\.(\w+)\(([^()]*)\)")
BUF_RE = re.compile(r"sky130_fd_sc_hd__(buf|clkbuf|dlygate\w*|dlymetal\w*|clkdlybuf\w*)_")
INV_RE = re.compile(r"sky130_fd_sc_hd__(inv|clkinv|clkinvlp|bufinv|clkdlyinv\w*)_")
FLOP_RE = re.compile(r"sky130_fd_sc_hd__(sdf|df|edf|sedf)\w*")


def norm(n: str) -> str:
    return n.strip().replace("\\", "").replace(" ", "")


def parse(path):
    text = open(path, encoding="utf-8", errors="replace").read()
    cells = {}
    for typ, name, body in CELL_RE.findall(text):
        cells[name.strip()] = (typ, {p: norm(n) for p, n in PIN_RE.findall(body)})
    return cells


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("netlist")
    ap.add_argument("--in-fmt", default="scan_in_i[%d]")
    ap.add_argument("--out-fmt", default="scan_out_o[%d]")
    ap.add_argument("--chains", type=int, default=8, help="number of scan port pairs to look for")
    ap.add_argument("--en-net")
    ap.add_argument("--out-gate-net", help="net every scan_out_o[n] must be ANDed with (crypto wipe-done); omit for the CPU macro")
    ap.add_argument("--allow-edge-hops", type=int, default=0, help="accepted number of rising-to-falling hops in the chains")
    ap.add_argument("--expect-chains", type=int)
    ap.add_argument("--expect-unscanned", type=int)
    ap.add_argument("--expect-length")
    ap.add_argument("--explain-qrx", help="regex: unscanned flops whose Q net matches are accounted for (crypto keys)")
    ap.add_argument("--explain-clk", help="comma list of clock roots (through buffers/inverters) whose flops are intentionally unscanned")
    ap.add_argument("--json")
    ap.add_argument("--seg-sel-port", help="port that selects the spliced JTAG segments into their chain")
    ap.add_argument("--seg-en-net", help="scan enable that the JTAG flops AND with --seg-sel-port")
    ap.add_argument("--seg-chain", type=int, default=5, help="index of the chain that carries the JTAG flops")
    ap.add_argument("--jtag-clock-mux", default="tck_i,scan_clk_i", help="leg0,leg1 ports of the JTAG clock mux")
    ap.add_argument("--expect-jtag-flops", type=int)
    a = ap.parse_args()
    if a.seg_sel_port and not a.seg_en_net:
        ap.error("--seg-sel-port needs --seg-en-net")

    cells = parse(a.netlist)
    problems = []
    raw = open(a.netlist, encoding="utf-8", errors="replace").read()
    if re.search(r"\bscan_(?:enable|in|out)_\d+\b", raw):
        problems.append("insert_dft's own ports (scan_enable_N / scan_in_N / scan_out_N) are still in the netlist")
    driver = {}  # net -> (cell, pin) for output pins
    for cname, (typ, pins) in cells.items():
        for pin, net in pins.items():
            if pin in ("Q", "X", "Y", "HI", "LO", "Q_N"):
                driver[net] = (cname, pin)

    seg_port = norm(a.seg_sel_port) if a.seg_sel_port else None
    leg = 1  # the leg that the splice muxes select: 1 = pin scan, 0 = TAP scan

    def splice_mux(cell):
        """True for a mux2 whose select comes, through buffers only, from the segment select port."""
        typ, pins = cells[cell]
        return seg_port is not None and re.match(r"sky130_fd_sc_hd__mux2_\d+$", typ) is not None and buf_root(pins.get("S", "")) == seg_port

    def buf_root(net):
        """Follow `net` back through buffers only."""
        for _ in range(64):
            d = driver.get(net)
            if d is None or not BUF_RE.match(cells[d[0]][0]):
                return net
            net = cells[d[0]][1].get("A", "")
        return net

    def trace_back(net):
        """Follow `net` back through buffers and splice muxes; return ('flop', cell) | ('port', net) | ('other', cell)."""
        for _ in range(64):
            d = driver.get(net)
            if d is None:
                return ("port", net)
            cell, pin = d
            typ, pins = cells[cell]
            if FLOP_RE.match(typ) and pin == "Q":
                return ("flop", cell)
            if BUF_RE.match(typ):
                net = pins.get("A", "")
                continue
            if splice_mux(cell):
                net = pins.get(f"A{leg}", "")
                continue
            return ("other", cell)
        return ("other", "loop")

    def root_net(net, stop=None):
        """Follow `net` back through buffers only, stopping at `stop`; return the net where the walk ends."""
        for _ in range(64):
            if net == stop:
                return net
            d = driver.get(net)
            if d is None:
                return net
            typ_, pins_ = cells[d[0]]
            if BUF_RE.match(typ_):
                net = pins_.get("A", "")
                continue
            return net
        return net

    def check_out_gate(k, out_net, last):
        """scan_out_o[k] must be and2(Q of the chain's last flop, wipe-done net); returns a list of problems."""
        want = norm(a.out_gate_net)
        out_net = root_net(out_net)  # later stages may add port/repair buffers after the gate
        d = driver.get(out_net)
        if d is None:
            return [f"chain {k}: {out_net} has no driver"]
        cell, _pin = d
        typ, pins_ = cells[cell]
        if not re.match(r"sky130_fd_sc_hd__and2_\d+$", typ):
            return [f"chain {k}: the scan-out port is driven (behind buffers only) by {typ} {cell}, expected an AND2 gated by {want} (no wipe-done gate)"]
        ins = [pins_.get("A", ""), pins_.get("B", "")]
        for flop_in, gate_in in (ins, ins[::-1]):
            if trace_back(flop_in) == ("flop", last) and root_net(gate_in, want) == want:
                return []
        return [
            f"chain {k}: AND {cell} on {out_net} has inputs {ins}: one must trace to the last flop {last} and the other to {want} "
            f"(found {[trace_back(i) for i in ins]}, roots {[root_net(i, want) for i in ins]})"
        ]

    scan = {c: v for c, v in cells.items() if re.match(r"sky130_fd_sc_hd__sdf", v[0])}
    nonscan = {c: v for c, v in cells.items() if FLOP_RE.match(v[0]) and c not in scan}

    pred = {}
    heads = defaultdict(list)
    succ_count = defaultdict(int)
    for c, (typ, pins) in scan.items():
        kind, who = trace_back(pins.get("SCD", ""))
        if kind == "other":
            problems.append(f"SCD of {c} is driven by {who}, not a flop Q or a scan-in port")
            continue
        pred[c] = (kind, who)
        succ_count[(kind, who)] += 1
    for key, n in succ_count.items():
        if n > 1:
            problems.append(f"{key[0]} {key[1]} feeds {n} SCD pins (a tree, not a chain)")

    nxt = {}
    for c, (kind, who) in pred.items():
        if kind == "flop":
            nxt[who] = c
    port_head = {}
    for c, (kind, who) in pred.items():
        if kind == "port":
            port_head[who] = c

    def falling(cell):
        """True when the flop captures on the falling edge of its clock source (inverters and the CLK_N pin)."""
        pins_of = scan[cell][1]
        net, odd = pins_of.get("CLK", pins_of.get("CLK_N", "")), "CLK" not in pins_of
        for _ in range(64):
            d = driver.get(net)
            if d is None:
                break
            typ, pins = cells[d[0]]
            if INV_RE.match(typ):
                odd = not odd
            elif not BUF_RE.match(typ):
                break
            net = pins.get("A", "")
        return odd

    def jtag_clock(cell):
        """True when the flop clock comes from the mux of the two --jtag-clock-mux ports, selected by the port."""
        pins_of = scan[cell][1]
        net = pins_of.get("CLK", pins_of.get("CLK_N", ""))
        legs = tuple(norm(x) for x in a.jtag_clock_mux.split(","))
        for _ in range(64):
            d = driver.get(net)
            if d is None:
                return False
            typ, pins_ = cells[d[0]]
            if INV_RE.match(typ) or BUF_RE.match(typ):
                net = pins_.get("A", "")
                continue
            return splice_mux(d[0]) and (buf_root(pins_.get("A0", "")), buf_root(pins_.get("A1", ""))) == legs
        return False

    def check_segments():
        """Rules of check 6 on the chains of the pin walk, then the walk back from every scan_out with leg A0."""
        nonlocal leg
        found = []
        if a.expect_jtag_flops is not None and len(jtag) != a.expect_jtag_flops:
            found.append(f"{len(jtag)} JTAG flops, expected {a.expect_jtag_flops}")
        if not jtag:
            found.append("no JTAG flop found")
        pin_members = {}
        for ch in chains:
            walk, cur = [], ch["first"]
            while cur is not None and cur not in walk:
                walk.append(cur)
                cur = nxt.get(cur)
            pin_members[ch["index"]] = walk
            on = [c for c in walk if c in jtag]
            if ch["index"] != a.seg_chain:
                if on:
                    found.append(f"chain {ch['index']} carries {len(on)} JTAG flops; only chain {a.seg_chain} may")
                continue
            kinds = "".join(("F" if falling(c) else "R") if c in jtag else "n" for c in walk)
            if len(on) != len(jtag):
                found.append(f"chain {a.seg_chain} carries {len(on)} of {len(jtag)} JTAG flops")
            if not re.fullmatch(r"F*n+R*", kinds):
                runs = " ".join(f"{m.group(1)}x{len(m.group(0))}" for m in re.finditer(r"(.)\1*", kinds))
                found.append(
                    f"chain {a.seg_chain}: order must be falling JTAG, other flops, rising JTAG; found {runs[:200]}"
                )
        leg = 0
        try:
            for ch in chains:
                k = ch["index"]
                out_net = norm(a.out_fmt % k)
                if a.out_gate_net:
                    d = driver.get(buf_root(out_net))
                    pins_ = cells[d[0]][1] if d else {}
                    want = norm(a.out_gate_net)
                    data = [pins_.get(p, "") for p in ("A", "B") if root_net(pins_.get(p, ""), want) != want]
                    end = trace_back(data[0]) if len(data) == 1 else ("other", out_net)
                else:
                    end = trace_back(out_net)
                walk, start = [], None
                kind, who = end
                while kind == "flop" and who not in walk:
                    walk.append(who)
                    kind, who = trace_back(cells[who][1].get("SCD", ""))
                start = who if kind == "port" else None
                on = [c for c in walk if c in jtag]
                if start != norm(a.in_fmt % k):
                    found.append(f"{seg_port} = 0: chain {k} traced back from scan_out ends at {kind} {who}")
                if on:
                    found.append(f"{seg_port} = 0: chain {k} carries {len(on)} JTAG flops")
                want_members = [c for c in pin_members[k] if c not in jtag]
                if [c for c in reversed(walk)] != want_members:
                    found.append(
                        f"{seg_port} = 0: chain {k} has {len(walk)} flops, not the {len(want_members)} "
                        "non-JTAG flops of the pin-scan chain"
                    )
        finally:
            leg = 1
        return found

    jtag = {c for c in scan if jtag_clock(c)} if seg_port else set()
    hops = []
    chains = []
    seen = set()
    for k in range(a.chains):
        pin_net = norm(a.in_fmt % k)
        out_net = norm(a.out_fmt % k)
        head = port_head.get(pin_net)
        if head is None:
            continue
        cur, length = head, 0
        while cur is not None and cur not in seen:
            seen.add(cur)
            length += 1
            last = cur
            cur = nxt.get(cur)
            if cur is not None and falling(cur) and not falling(last):
                hops.append((k, length, last, cur))
        if cur is not None:
            problems.append(f"chain {k} loops at {cur}")
        if a.out_gate_net:
            problems.extend(check_out_gate(k, out_net, last))
        else:
            end = trace_back(out_net)
            if end != ("flop", last):
                problems.append(f"chain {k}: {out_net} is driven by {end}, expected the last flop {last}")
        chains.append({"index": k, "length": length, "first": head, "last": last})
    if len(hops) != a.allow_edge_hops:
        problems.append(f"{len(hops)} falling-edge flops follow a rising-edge flop, expected {a.allow_edge_hops} "
                        f"(chain, position, flops: {hops[:3]})")
    orphans = [c for c in scan if c not in seen]
    if orphans:
        problems.append(f"{len(orphans)} scan flops are on no chain (first: {orphans[:3]})")
    stray = [p for p in port_head if p not in {norm(a.in_fmt % k) for k in range(a.chains)}]
    if stray:
        problems.append(f"scan flops fed from unexpected port(s) {stray}")

    # SCE: after repair_design / CTS the enable net is a buffer tree; trace each pin back to its root.
    roots = defaultdict(int)
    stop = norm(a.en_net) if a.en_net else None

    def gate_sig(cell):
        """(function, input roots) of a cell, inputs followed back through buffers: two cells with the same signature are the same gate."""
        typ, pins_ = cells[cell]
        fn = re.sub(r"_\d+$", "", typ.replace("sky130_fd_sc_hd__", ""))
        ins = sorted((pn, root_net(n)) for pn, n in pins_.items() if pn not in ("X", "Y", "Q", "Q_N", "HI", "LO"))
        return fn, tuple(ins)

    ref_sig = None
    if stop and driver.get(stop):
        ref_sig = gate_sig(driver[stop][0])

    def sce_root(net):
        for _ in range(64):
            if net == stop:
                return stop
            d = driver.get(net)
            if d is None:
                return net
            cell, _pin = d
            typ, pins_ = cells[cell]
            if BUF_RE.match(typ):
                net = pins_.get("A", "")
                continue
            # the resizer clones the enable gate to split fanout (cloneN): same function, same input nets = same root
            if ref_sig is not None and gate_sig(cell) == ref_sig:
                return stop
            return f"{typ.replace('sky130_fd_sc_hd__', '')}:{cell}"
        return "loop"

    def jtag_enable(cell):
        """True when the SE of the flop comes, through buffers, from AND2(--seg-en-net, segment select port)."""
        net = buf_root(scan[cell][1].get("SCE", ""))
        d = driver.get(net)
        if d is None or not re.match(r"sky130_fd_sc_hd__and2_\d+$", cells[d[0]][0]):
            return False
        pins_ = cells[d[0]][1]
        want = norm(a.seg_en_net)
        ins = [root_net(pins_.get("A", ""), want), root_net(pins_.get("B", ""), want)]
        return sorted(ins) == sorted([want, seg_port])

    bad_jtag = [c for c in jtag if not jtag_enable(c)]
    if bad_jtag:
        problems.append(
            f"{len(bad_jtag)} JTAG flops do not have SE = AND2({a.seg_en_net}, {seg_port}) (first: {sorted(bad_jtag)[:3]})"
        )
    for c, (_, pins) in scan.items():
        if c not in jtag:
            roots[sce_root(pins.get("SCE", ""))] += 1
    sce_nets = set(roots)
    if len(roots) != 1:
        problems.append(f"SCE pins trace to {len(roots)} different roots, expected exactly 1: {sorted(roots.items(), key=lambda kv: -kv[1])[:4]}")
    elif a.en_net and next(iter(roots)) != norm(a.en_net):
        problems.append(f"SCE root is {next(iter(roots))}, expected {a.en_net}")

    if a.explain_qrx or a.explain_clk:
        qrx = re.compile(a.explain_qrx) if a.explain_qrx else None
        clk_roots = set(norm(x) for x in (a.explain_clk or "").split(",") if x)

        def clk_root(net):
            for _ in range(64):
                d = driver.get(net)
                if d is None:
                    return net
                cell, _pin = d
                typ, pins_ = cells[cell]
                if BUF_RE.match(typ) or re.match(r"sky130_fd_sc_hd__(inv|clkinv)_", typ):
                    net = pins_.get("A", "")
                    continue
                return f"{typ}:{cell}"
            return "loop"

        unexplained = []
        by_reason = defaultdict(int)
        for c, (typ, pins) in nonscan.items():
            if qrx and qrx.search(pins.get("Q", "")):
                by_reason["qnet-regex"] += 1
            elif clk_root(pins.get("CLK", "")) in clk_roots:
                by_reason["clock:" + clk_root(pins.get("CLK", ""))] += 1
            else:
                unexplained.append(c)
        print("unscanned flops explained by:", dict(by_reason))
        if unexplained:
            problems.append(f"{len(unexplained)} unscanned flops are not explained by the exclusion rules (first: {unexplained[:3]})")
    if seg_port:
        problems.extend(check_segments())
    lengths = [c["length"] for c in chains]
    if a.expect_chains is not None and len(chains) != a.expect_chains:
        problems.append(f"{len(chains)} chains, expected {a.expect_chains}")
    if a.expect_unscanned is not None and len(nonscan) != a.expect_unscanned:
        problems.append(f"{len(nonscan)} non-scan flops, expected {a.expect_unscanned}")
    if a.expect_length and [int(x) for x in a.expect_length.split(",")] != lengths:
        problems.append(f"chain lengths {lengths}, expected {a.expect_length}")

    result = {
        "scan_flops": len(scan),
        "unscanned_flops": len(nonscan),
        "chains": chains,
        "chain_lengths": lengths,
        "sce_roots": dict(roots),
        "edge_hops": hops,
        "problems": problems,
    }
    if seg_port:
        result["jtag_flops"] = len(jtag)
        print(f"JTAG flops {len(jtag)} ({sum(falling(c) for c in jtag)} falling) on chain {a.seg_chain}")
    print(f"scan flops {len(scan)}  unscanned flops {len(nonscan)}  chains {len(chains)}  lengths {lengths}")
    print(f"SCE roots: {result['sce_roots']}")
    for p in problems[:20]:
        print("FAIL:", p)
    if a.json:
        json.dump(result, open(a.json, "w"), indent=1)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
