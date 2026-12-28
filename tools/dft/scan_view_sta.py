#!/usr/bin/env python3
"""Scan-view sign-off of a finished LibreLane run: slew, cap, hold and setup after routing.

usage: scan_view_sta.py RUN_DIR [--sdc SDC] [--sta STA] [--views scan,nocase] [--corners C,...]
                        [--fail-on slew,cap,SCD,latchD] --out DIR

Views: ``scan`` is the scan-mode SDC, ``nocase`` is the sign-off SDC without its case analysis (all
constant nets live), ``func`` is the sign-off SDC. Libraries come from resolved.json of the run.
Exit 0: no violation of a --fail-on class. 1: violations. 2: a tool run gave no complete result.
Doc: tm:pd:sky130-soc-plugin-librelane-cvt-tcl-scan-insert
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASE_PORTS = "scan_mode_i scan_en_i scan_rst_ni"
ROOT_NETS = {"core_clk", "cpu_core_clk", "cpu_gated_clk", "tck_dft"}
DRV_RE = re.compile(r"^(\S+)\s+([\d.]+)\s+([\d.]+)\s+-[\d.]+\s+\(VIOLATED\)")
PIN_CLASSES = ("SCD", "SCE", "D", "latchD", "other")


def pin_class(endpoint: str) -> str:
    """Class of a timing endpoint: scan data, scan enable, data, lock-up latch data or other."""
    name = endpoint.replace("\\", "")
    if ".u_lockup." in name and name.endswith("/D"):
        return "latchD"
    pin = name.rpartition("/")[2]
    return pin if pin in ("SCD", "SCE", "D") else "other"


def clock_trees(netlist: str) -> dict:
    """{instance: root net of its clock pin}, traced back through buffers and clock inverters."""
    cells = {}
    for typ, inst, body in re.findall(
        r"\n\s*([A-Za-z]\w+)\s+(\\\S+|\w+)\s*\((.*?)\);", netlist, re.S
    ):
        pins = {p: n.replace("\\", "").strip() for p, n in re.findall(r"\.(\w+)\(([^()]*)\)", body)}
        cells[inst.replace("\\", "")] = (typ, pins)
    driver = {}
    for typ, pins in cells.values():
        if re.search(r"__(clkbuf|buf|clkinv|inv|clkdlybuf\w*|dly\w*)_\d+$", typ):
            for out in ("X", "Y"):
                if out in pins:
                    driver[pins[out]] = pins.get("A", "")
    trees = {}
    for name, (_typ, pins) in cells.items():
        net = next((pins[c] for c in ("CLK", "CLK_N", "clk0", "clk1", "clk_i") if c in pins), None)
        if net is None:
            continue
        # stop at the named clock roots, so the trees behind one mux stay apart
        while net in driver and net not in ROOT_NETS:
            net = driver[net]
        trees[name] = net
    return trees


def tree_pairs(paths: dict, trees: dict) -> dict:
    """Count and worst slack of {endpoint: (slack, startpoint)} by (launch tree, capture tree)."""
    out: dict = {}
    for end, (slack, start) in paths.items():
        key = "->".join(
            trees.get(p.replace("\\", "").rpartition("/")[0] or p, "port") for p in (start, end)
        )
        row = out.setdefault(key, {"count": 0, "worst": 0.0})
        row["count"] += 1
        row["worst"] = min(row["worst"], slack)
    return dict(sorted(out.items(), key=lambda kv: kv[1]["worst"]))


def parse_report(text: str) -> dict:
    """Return the violations of one tool log. Raise ValueError when the run did not finish."""
    if "\n== done" not in text:
        raise ValueError("no completion line")
    out: dict = {"slew": [], "cap": [], "hold": {}, "setup": {}}
    kind = None
    for line in text.splitlines():
        if line.startswith("max slew"):
            kind = "slew"
        elif line.startswith("max capacitance"):
            kind = "cap"
        elif line.startswith("PATH "):
            _tag, delay, start, endpoint, slack = line.split()
            group = out["hold" if delay == "min" else "setup"].setdefault(pin_class(endpoint), {})
            if endpoint not in group or float(slack) < group[endpoint][0]:
                group[endpoint] = (float(slack), start)
        else:
            m = DRV_RE.match(line)
            if m and kind:
                out[kind].append((m.group(1), float(m.group(3))))
    return out


def summarise(parsed: dict, trees: dict | None = None) -> dict:
    """Counts and worst values of one parsed report; with `trees`, also by clock tree pair."""
    out: dict = {}
    for kind in ("slew", "cap"):
        rows = parsed[kind]
        out[kind] = {"count": len(rows), "worst": max((v for _p, v in rows), default=0.0)}
    for kind in ("hold", "setup"):
        out[kind] = {
            c: {"count": len(v), "worst": min(s for s, _p in v.values())}
            for c, v in sorted(parsed[kind].items())
        }
        if trees is not None:
            for c, v in parsed[kind].items():
                out[kind][c]["trees"] = tree_pairs(v, trees)
    return out


def failures(summary: dict, fail_on: list[str]) -> list[str]:
    """Return the failing classes of one summary. A pin class covers hold only."""
    found = [k for k in ("slew", "cap") if k in fail_on and summary[k]["count"]]
    found += [f"hold {c}" for c in PIN_CLASSES if c in fail_on and c in summary["hold"]]
    if "setup" in fail_on and summary["setup"]:
        found.append("setup")
    return found


def pick(table: dict, corner: str) -> list[str]:
    """Entries of a {pattern: files} map that match the corner name."""
    hits = [f for pat, files in table.items() if fnmatch.fnmatch(corner, pat) for f in files]
    return list(dict.fromkeys(hits))


def relocate(lib: str) -> str:
    """The library file, taken from this tree when the worktree of the run is gone."""
    tail = lib.partition("/pnr/")[2]
    local = HERE.parents[1] / "pnr" / tail
    if Path(lib).exists() or not tail or not local.exists():
        return lib
    print(f"note: {lib} is gone, using {local}", file=sys.stderr)
    return str(local)


def tcl_script(cfg: dict, run: Path, corner: str, view: str, sdc: Path) -> str:
    """The OpenSTA script of one corner and view."""
    rc = corner.split("_")[0]
    netlists = sorted(run.glob("*-openroad-fillinsertion/*.nl.v")) or sorted(
        run.glob("final/nl/*.nl.v")
    )
    spefs = sorted(run.glob(f"*-openroad-rcx/{rc}/*.spef"))
    if not netlists or not spefs:
        raise SystemExit(f"{run}: no final netlist or no {rc} SPEF")
    libs = pick(cfg["LIB"], corner)
    for name, macro in cfg.get("MACROS", {}).items():
        found = pick(macro["lib"], corner)
        if not found:
            raise SystemExit(f"{corner}: no library for macro {name}")
        libs += found
    lines = [f"read_liberty {relocate(f)}" for f in libs]
    lines += [
        f"read_verilog {netlists[-1]}",
        f"link_design {cfg['DESIGN_NAME']}",
        f"set ::env(CVT_SDC_SCAN_VIEW) {int(view == 'scan')}",
        f"read_sdc {sdc}",
        f"read_spef {spefs[0]}",
        "set_propagated_clock [all_clocks]",
    ]
    if view == "nocase":
        lines.append(f"unset_case_analysis [get_ports {{{CASE_PORTS}}}]")
    lines.append("report_check_types -max_slew -max_capacitance -violators")
    # The tester holds the primary inputs through capture: hold from a port is not a real path, and its
    # worst path would hide the flop to flop path to the same pin.
    lines.append("set_false_path -hold -from [all_inputs -no_clocks]")
    for delay in ("min", "max"):
        lines.append(
            f"foreach p [find_timing_paths -path_delay {delay} -slack_max 0.0 "
            "-group_path_count 100000 -endpoint_path_count 1] "
            f'{{puts "PATH {delay} [get_full_name [get_property $p startpoint]] '
            "[get_full_name [get_property $p endpoint]] "
            '[get_property $p slack]"}'
        )
    lines.append('puts "== done"')
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Run OpenSTA for each corner and view, write summary.json and give the verdict."""
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--sdc", type=Path, help="sign-off SDC (default: SIGNOFF_SDC_FILE of the run)")
    ap.add_argument("--sta", default=shutil.which("sta") or "sta")
    ap.add_argument("--views", default="scan,nocase")
    ap.add_argument("--corners", help="default: STA_CORNERS of the run")
    ap.add_argument("--fail-on", default="slew,cap,SCD,latchD")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)

    cfg = json.loads((a.run_dir / "resolved.json").read_text(encoding="utf-8"))
    sdc = (a.sdc or Path(cfg["SIGNOFF_SDC_FILE"])).resolve()
    a.out.mkdir(parents=True, exist_ok=True)
    scan_sdc = a.out.resolve() / "scan_view.sdc"
    subprocess.run(
        [
            sys.executable,
            str(HERE / "make_scan_analysis_sdc.py"),
            "--scan-mode",
            str(scan_sdc),
            str(sdc),
        ],
        check=True,
    )
    corners = a.corners.split(",") if a.corners else cfg["STA_CORNERS"]
    netlist = sorted(a.run_dir.glob("*-openroad-fillinsertion/*.nl.v")) or sorted(
        a.run_dir.glob("final/nl/*.nl.v")
    )
    trees = clock_trees(netlist[-1].read_text(encoding="utf-8")) if netlist else {}
    result: dict = {}
    bad: list[str] = []
    for corner in corners:
        for view in a.views.split(","):
            tag = f"{corner}.{view}"
            script = a.out / f"{tag}.tcl"
            script.write_text(
                tcl_script(cfg, a.run_dir, corner, view, scan_sdc if view == "scan" else sdc),
                encoding="utf-8",
            )
            log = a.out / f"{tag}.log"
            with log.open("w", encoding="utf-8") as fh:
                subprocess.run(
                    [a.sta, "-no_splash", "-exit", str(script)],
                    stdout=fh,
                    stderr=subprocess.STDOUT,
                    check=False,
                )
            try:
                summary = summarise(parse_report(log.read_text(encoding="utf-8")), trees)
            except ValueError as err:
                print(f"{tag}: ERROR {err}, see {log}")
                return 2
            # the no-case view mixes modes, so only its electrical checks count
            wanted = a.fail_on.split(",")
            if view == "nocase":
                wanted = [w for w in wanted if w in ("slew", "cap")]
            found = failures(summary, wanted)
            bad += [f"{tag}: {f}" for f in found]
            result[tag] = summary
            print(f"{tag}: {json.dumps(summary)}", flush=True)
    (a.out / "summary.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print("FAIL: " + "; ".join(bad) if bad else "PASS")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
