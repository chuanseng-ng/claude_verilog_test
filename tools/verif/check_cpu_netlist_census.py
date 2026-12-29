#!/usr/bin/env python3
"""Tripwire: the forwarding-select flops survived synthesis (bead gc0y deliverable 4).

This is NOT a general correctness proof.  It guards the ONE known casualty of the dud4 defect:
with the hazard-unit port connections elaborated as ``5'x`` the Synlig netlist had no ``fwd_b_*``
nets/flops and 5 fewer flops (4863 vs 4868 on main RTL, 4829 vs 4834 on the pinned RTL).

Checks on a flat Yosys gate netlist (Verilog):
  * every ``--require-net`` regex (default: the three fwd_b_* registers) matches a declared net;
  * the number of flop instances (cells matching ``--flop-regex``) is inside [min, max].
Defaults are the Sky130 ``rv32i_cpu_top`` numbers: 5717 flops, band -66/+84 for RTL growth.
The count includes the in-macro MBIST controller, the MBIST read-data registers of the ten cache
SRAMs (``mem_collar_rdreg``) and their observe flops (``sram_obs``).  A netlist without the
read-data registers is below the band.  The committed macro netlist predates them: the tool knows it
by its sha256 and judges it against 5409 flops.
Re-centre the band, with the measured attribution, whenever the macro RTL deliberately grows; the
fwd_b_* net check does not move.  The ASAP7 netlists do not keep these net names, so use
``--require-net`` overrides or only the flop band there.  Exit 0 pass, 1 tripwire fired,
2 unreadable/empty input.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

DEFAULT_NETS = [r"fwd_b_sel_r\[", r"fwd_b_ex1c_r", r"fwd_b_ex1b2_r"]
# Flop count of the synthesised netlist, and the room below and above it.
CENTRE_FLOPS = 5717
BELOW = 66
ABOVE = 84
# The committed Sky130 macro netlist has no MBIST read-data register. It is known by the sha256
# of its text.
# Remove these two names when new macro views are committed.
OLD_MACRO_SHA256 = "d027267f9789fa9e4e48e86eeeb5c668e873642491a2e0d8f13da359e51e312d"
OLD_MACRO_FLOPS = 5409
DEFAULT_FLOP = r"^\s*sky130_fd_sc_hd__(?:s?df(?:xtp|rtp|stp|bbp|xbp|rbp|sbp))\w*\s"


def census(text: str, nets: list[str], flop_regex: str) -> dict:
    """Count matching nets (declared) and flop instances."""
    net_hits = {
        n: len(re.findall(r"^\s*(?:wire|input|output)\b[^;\n]*" + n, text, re.M)) for n in nets
    }
    flops = len(re.findall(flop_regex, text, re.M))
    return {"nets": net_hits, "flops": flops}


def main(argv: list[str] | None = None) -> int:
    """Command line entry."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    ap.add_argument("netlist", type=Path)
    ap.add_argument("--require-net", action="append", default=None, help="regex; repeatable")
    ap.add_argument("--flop-regex", default=DEFAULT_FLOP)
    ap.add_argument("--min-flops", type=int, help="default: centre minus 66")
    ap.add_argument("--max-flops", type=int, help="default: centre plus 84")
    args = ap.parse_args(argv)
    try:
        raw = args.netlist.read_bytes()
    except OSError as exc:
        print(f"check_cpu_netlist_census: cannot read {args.netlist}: {exc}", file=sys.stderr)
        return 2
    text = raw.decode("utf-8", errors="replace")
    if "module " not in text:
        print(
            "check_cpu_netlist_census: no Verilog module in input (never a pass)", file=sys.stderr
        )
        return 2
    nets = DEFAULT_NETS if args.require_net is None else args.require_net
    res = census(text, nets, args.flop_regex)
    bad = [f"required net /{n}/ not declared" for n, c in res["nets"].items() if c == 0]
    centre = CENTRE_FLOPS
    if hashlib.sha256(raw).hexdigest() == OLD_MACRO_SHA256:
        centre = OLD_MACRO_FLOPS
        print(f"census: committed macro netlist without MBIST read-data registers, centre {centre}")
    low = centre - BELOW if args.min_flops is None else args.min_flops
    high = centre + ABOVE if args.max_flops is None else args.max_flops
    if not low <= res["flops"] <= high:
        bad.append(f"flop count {res['flops']} outside [{low}, {high}]")
    print(f"census: flops={res['flops']} nets={res['nets']}")
    for b in bad:
        print(f"TRIPWIRE: {b}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
