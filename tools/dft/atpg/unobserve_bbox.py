#!/usr/bin/env python3
"""Remove the black-box input pins from the observation points of an ATPG cut.

usage: unobserve_bbox.py --cut cut.blif --map map.json --out cut_nobb.blif

mk_cut.py exposes the input pins of each black box (the SRAM macros) as outputs of the cut, so a
fault that reaches only such a pin counts as detected.  No tester can see those pins.  This tool
drops them from `.outputs`, and only there: the gates and the fault sites stay, so the fault universe
is the same as in the input cut.  A fault with no other observation point then comes out of the ATPG
as untestable.  It is not redundant in silicon.  Give the status of the unmodified cut to
coverage_split.py as --baseline-status, so that each such fault counts against the coverage.

map.json is the output of pattern_map.py: its outputs of kind `bb` are the black-box input pins.

Doc: tm:ch:dft-architecture:1822-cpu-rung
"""

import argparse
import json
import re
import sys
from pathlib import Path


def bbox_outputs(mapping: dict) -> set[str]:
    """Names of the cut outputs that are input pins of a black box."""
    return {o["name"] for o in mapping["outputs"] if o["kind"] == "bb"}


def unobserve(text: str, gone: set[str]) -> tuple[str, int]:
    """(cut without the outputs `gone`, number removed).  Each name of `gone` must be an output."""
    text = text.replace("\\\n", " ")
    m = re.search(r"^\.outputs(.*)$", text, re.M)
    if not m:
        raise SystemExit("no .outputs line in the cut")
    have = m.group(1).split()
    absent = sorted(gone - set(have))
    if absent:
        raise SystemExit(f"{len(absent)} names are not outputs of the cut, e.g. {absent[:3]}")
    keep = [o for o in have if o not in gone]
    if not keep and not re.search(r"^\.latch", text, re.M):
        raise SystemExit("the cut would have no observation point")
    line = " ".join([".outputs"] + keep)
    return text[: m.start()] + line + text[m.end() :], len(have) - len(keep)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut", required=True)
    ap.add_argument("--map", required=True, help="map.json of pattern_map.py")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    gone = bbox_outputs(json.loads(Path(a.map).read_text()))
    if not gone:
        raise SystemExit("the map has no black-box input pin")
    new, n = unobserve(Path(a.cut).read_text(), gone)
    Path(a.out).write_text(new)
    print(json.dumps({"bbox_outputs_removed": n}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
