#!/usr/bin/env python3
"""Check that each capture flop behind a sky130 SRAM dout pin samples while dout is still valid.

When the next operation on a port is a read, dout stops being valid a short time after the next
rising clock edge. The Liberty view cannot express this, so STA hold does not cover it. For every
earliest path from a dout pin:

  margin = SRAM clock arrival + window + minimum data delay - (capture clock arrival + hold)

with both clock arrivals measured from their edge. The input is the JSON that
pnr/scripts/sta_sram_dout_window.tcl writes. The SRAM clock arrival is the early arrival of the
launching (falling) edge, used for the rising edge too.
Exit 0: every margin is positive. Exit 1: a margin is not, or a flop captures on a falling edge.
Exit 2: nothing could be checked.
Doc: tm:pd:sky130-sram-timing-views
"""

import argparse
import json
import sys

# Time in ns from the rising clock edge until dout leaves its value (80 % on the way down), at the
# smallest load: the earliest of the two ports in the SPICE runs of the extracted macros.
WINDOW_NS = {
    "sky130_sram_4kbyte_1rw1r_32x1024_8": {"ff": 2.14, "tt": 3.38, "ss": 7.57},
    "sky130_sram_1kbyte_1rw1r_32x256_8": {"ff": 1.54, "tt": 2.90, "ss": 7.33},
}


def margin_ns(path, window):
    """Return the margin of one path in ns."""
    launch = path["source_clock_path"]
    sram_clock = launch[-1]["arrival"] - launch[0]["arrival"]
    data = path["data_arrival_time"] - path["source_path"][0]["arrival"]
    capture = path["required_time"] - path["target_clock_path"][0]["arrival"]
    return (sram_clock + data - capture) * 1e9 + window


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("report", help="JSON of the dout hold paths of one corner")
    ap.add_argument("--corner", required=True, choices=["ff", "tt", "ss"])
    ap.add_argument("--window-ns", type=float, help="use this window for every macro")
    args = ap.parse_args(argv)
    with open(args.report, encoding="utf-8") as fh:
        paths = json.load(fh).get("checks", [])

    margins, falling, other_clock = [], [], 0
    for p in paths:
        if p.get("source_clock") != p.get("target_clock"):
            other_clock += 1
            continue
        if p["target_clock_edge"] != "rise":
            falling.append(p["endpoint"])
            continue
        cell = p["source_path"][0]["cell"]
        window = args.window_ns
        if window is None:
            window = WINDOW_NS.get(cell, {}).get(args.corner)
        if window is None:
            print(f"ERROR: no {args.corner} window for {cell}")
            return 2
        margins.append((margin_ns(p, window), p["startpoint"], p["endpoint"]))

    print(
        f"DOUT-WINDOW {args.corner}: {len(margins)} paths checked, "
        f"{other_clock} paths to another clock"
    )
    if not margins and not falling:
        print("ERROR: no path was checked")
        return 2
    bad = sorted(m for m in margins if m[0] <= 0)
    if margins:
        print(f"worst margin {min(margins)[0]:.3f} ns; {len(bad)} endpoints at or below zero")
    for m, start, end in bad[:10]:
        print(f"  {m:.3f}  {start} -> {end}")
    for end in falling[:10]:
        print(f"  falling-edge capture, not covered by the window: {end}")
    return 1 if bad or falling else 0


if __name__ == "__main__":
    sys.exit(main())
