#!/usr/bin/env python3
"""Write one Liberty view of a sky130 SRAM macro per PVT corner family (tt, ss, ff) from the PDK
view.

The PDK ships one typical view from an analytical model. This script copies it and changes only:
  * the clk -> dout delay and output transition tables, from sram_access_times.csv;
  * the input hold constraints: PDK value plus the internal clock delay of the macro (CORNERS
    below);
  * max_transition 0.04 -> 0.5 (no sky130_fd_sc_hd driver can meet 0.04);
  * the library name and the operating conditions.
Input setup stays at the PDK value: the internal clock delay makes the real setup requirement
smaller.
The PDK is not changed. Doc: tm:pd:sky130-sram-timing-views

  python3 pnr/scripts/gen_sram_timing_libs.py            write the views
  python3 pnr/scripts/gen_sram_timing_libs.py --check    fail if a committed view differs
"""

import argparse
import csv
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TABLE = REPO / "pnr/sky130/sram_timing/sram_access_times.csv"
OUT_DIR = REPO / "pnr/sky130/sram_timing"
MACRO = "sky130_sram_1kbyte_1rw1r_32x256_8"
PDK_LIB = f"sky130A/libs.ref/sky130_sram_macros/lib/{MACRO}_TT_1p8V_25C.lib"
# corner family: (voltage, temperature, internal clock delay in ns that is added to the input hold).
# ff was not simulated; it takes the typical delay, which is larger than the real one (safe for
# hold).
CORNERS = {"tt": (1.80, 25, 0.35), "ss": (1.60, 100, 0.61), "ff": (1.95, -40, 0.35)}


def read_table(path, macro, corner):
    """Return {port: [(load_pf, delay_ns, slew_ns), ...]} in load order."""
    rows = [ln for ln in Path(path).read_text().splitlines() if ln and not ln.startswith("#")]
    out = {}
    for r in csv.DictReader(rows):
        if r["macro"] == macro and r["corner"] == corner:
            out.setdefault(int(r["port"]), []).append(
                (float(r["load_pf"]), float(r["delay_ns"]), float(r["slew_ns"]))
            )
    if sorted(out) != [0, 1] or any(len(v) != 3 for v in out.values()):
        raise ValueError(f"{path}: need three loads for ports 0 and 1 of {macro} at {corner}")
    return {p: sorted(v) for p, v in out.items()}


def _sub(pattern, repl, text, count, what):
    """re.sub that fails when the number of matches is not the expected one."""
    text, n = re.subn(pattern, repl, text, flags=re.S)
    if n != count:
        raise ValueError(f"{what}: expected {count} matches, found {n}")
    return text


def _table(name, loads, values):
    row = '"' + ", ".join(f"{v:g}" for v in values) + '"'
    return (
        f'{name}(CELL_TABLE) {{\n            index_1("0.00125, 0.005, 0.04");\n'
        f'            index_2("{", ".join(f"{v:g}" for v in loads)}");\n'
        f"            values({row},\\\n                   {row},\\\n                   "
        f"{row});\n            }}"
    )


def _port_tables(block, data, port):
    loads = [d[0] for d in data]
    for name, col in (
        ("cell_rise", 1),
        ("cell_fall", 1),
        ("rise_transition", 2),
        ("fall_transition", 2),
    ):
        new = _table(name, loads, [d[col] for d in data])
        block = _sub(
            name + r"\(CELL_TABLE\)\s*\{.*?\}", lambda _: new, block, 1, f"dout{port} {name}"
        )
    return block


def _add_hold(text, delay):
    """Add delay to every value of every hold_rising constraint table."""

    def shift(m):
        return re.sub(r"-?\d+\.\d+", lambda v: f"{float(v.group(0)) + delay:.3f}", m.group(0))

    pattern = r"timing_type\s*:\s*hold_rising;.*?fall_constraint\(CONSTRAINT_TABLE\)\s*\{.*?\}"
    new, n = re.subn(pattern, shift, text, flags=re.S)
    if n == 0:
        raise ValueError("no hold_rising constraint found")
    return new


def make_view(text, table_path, corner):
    """Return the Liberty text of one corner family, made from the PDK Liberty text."""
    voltage, temp, hold_delay = CORNERS[corner]
    data = read_table(table_path, MACRO, corner)
    text = _sub(
        r"library\s*\(\s*(\w+?)_TT_1p8V_25C_lib\s*\)",
        lambda m: f"library ({m.group(1)}_{corner}_lib)",
        text,
        1,
        "library name",
    )
    text = _sub(
        r"(operating_conditions\s*\(\s*OC\s*\)\s*\{[^}]*?voltage\s*:\s*)[\d.]+(\s*;[^}]*?temperature\s*:\s*)-?[\d.]+",
        lambda m: f"{m.group(1)}{voltage:g}{m.group(2)}{temp}",
        text,
        1,
        "operating conditions",
    )
    text = _sub(
        r"(nom_voltage\s*:\s*)[\d.]+", lambda m: f"{m.group(1)}{voltage:g}", text, 1, "nom_voltage"
    )
    text = _sub(
        r"(nom_temperature\s*:\s*)-?[\d.]+",
        lambda m: f"{m.group(1)}{temp}",
        text,
        1,
        "nom_temperature",
    )
    text = _sub(
        r"(voltage_map\s*\(\s*VCCD1\s*,\s*)[\d.]+",
        lambda m: f"{m.group(1)}{voltage:g}",
        text,
        1,
        "voltage_map",
    )
    text, n = re.subn(r"(max_transition\s*:\s*)0\.04\b", r"\g<1>0.5", text)
    if n == 0:
        raise ValueError("no max_transition 0.04 found")
    head0, sep, tail = text.partition("bus(dout0)")
    mid, sep1, tail = tail.partition("bus(addr0)")
    mid2, sep2, tail = tail.partition("bus(dout1)")
    dout1, sep3, rest = tail.partition("bus(addr1)")
    if not (sep and sep1 and sep2 and sep3):
        raise ValueError("unexpected bus order in the PDK Liberty")
    text = (
        head0
        + sep
        + _port_tables(mid, data[0], 0)
        + sep1
        + mid2
        + sep2
        + _port_tables(dout1, data[1], 1)
        + sep3
        + rest
    )
    text = _add_hold(text, hold_delay)
    header = (
        f"/* Generated by pnr/scripts/gen_sram_timing_libs.py from the PDK view "
        f"{MACRO}_TT_1p8V_25C.lib\n"
        f"   and sram_access_times.csv. Corner family {corner}: {voltage:g} V, {temp} C, input "
        f"hold + {hold_delay:g} ns.\n"
        "   Do not edit. Doc: tm:pd:sky130-sram-timing-views */\n"
    )
    return header + text


def view_path(corner):
    return OUT_DIR / f"{MACRO}_{corner}.lib"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--pdk-lib", type=Path, help="PDK Liberty (default: under PDK_ROOT)")
    args = ap.parse_args(argv)
    src = args.pdk_lib
    if src is None:
        root = os.environ.get("PDK_ROOT") or str(
            Path.home() / ".ciel/ciel/sky130/versions/0fe599b2afb6708d281543108caf8310912f54af"
        )
        src = Path(root) / PDK_LIB
    text = src.read_text()
    bad = []
    for corner in CORNERS:
        new = make_view(text, TABLE, corner)
        dst = view_path(corner)
        if args.check:
            if not dst.is_file() or dst.read_text() != new:
                bad.append(dst)
        else:
            dst.write_text(new)
            print("wrote", dst.relative_to(REPO))
    if bad:
        print(
            "stale SRAM timing views:",
            ", ".join(str(p.relative_to(REPO)) for p in bad),
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
