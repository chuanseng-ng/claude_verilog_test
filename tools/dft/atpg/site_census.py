#!/usr/bin/env python3
"""Account for every cell-pin fault site of a netlist against the cell-pin ATPG cut (mk_cut.py --cellpin).

usage: site_census.py --cut-dir DIR --full-netlist FILE [--full-netlist FILE ...] [--out DIR] [--cpu-prefix u_cpu.]

The universe is every signal pin of every Sky130 cell of the netlist before the ATPG exclusions.  It comes from the netlist
and the Liberty models, not from the cut.  Each site is `kept` (in cut_sites.txt, wired as in the netlist) or has one class:

  excluded-flop-capture  a pin of a flop that the cut excludes, or logic that reaches a data pin of such a flop
  hold-masked-capture    logic that reaches only the D pin of a hold-masked flop (the pin itself included)
  clock-or-reset         clock pins, clock-tree cells, logic that reaches only clock or reset pins
  truly-unconnected      no load
  other                  everything else; the detail names what it reaches

The tool fails if the sum of kept and dropped sites is not the total, if a wrapped pin of the cut netlist has no pin
buffer, if cut_sites.txt names something that is not a pin buffer, or if the two netlists do not correspond.
Writes cut_dropped.tsv (one row per site that is not kept) and cut_site_census.json.

Doc: tm:ch:dft-architecture:1823-flat-atpg
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_graph as ag  # noqa: E402
from netlist_lib import CLOCK_PINS, FLOP_TYPE_RE, Cell, norm  # noqa: E402

CLASSES = ("kept", "excluded-flop-capture", "hold-masked-capture", "clock-or-reset", "truly-unconnected", "other")
RESET_PINS = ("RESET_B", "SET_B")
PHYSICAL_RE = re.compile(r"\n\s*(sky130_(?:fd|ef)_sc_hd__(fill|decap|tapvpwrvgnd|diode)\w*)\s+(?:\\\S+|\w+)\s*\(.*?\);", re.S)
LATCH_RE = re.compile(r"sky130_fd_sc_hd__dl[rx]\w*")  # transparent latches; dly* cells are delay buffers
CLOCK_GATE_RE = re.compile(r"sky130_fd_sc_hd__sdlclkp\w*")
SITE_RE = re.compile(r"^u_dut\.(.+)\.cvtpin_(\w+)$")
OUTPUT_RE = re.compile(r"^\s*output\s+(?:\[(\d+):(\d+)\]\s*)?(\S+?)\s*;", re.M)
STD_CELL_RE = re.compile(r"sky130_(fd|ef)_sc_hd__")
MACRO_CLOCK_RE = re.compile(r"^(clk\d?|clk_i)$")

Pin = Tuple[str, str]  # (instance, pin)


class CensusError(Exception):
    """The cut and the netlist do not account for each other."""


class Buffer(NamedTuple):
    site: str  # output net of the pin buffer: the fault site of the cut
    source: str  # its input net


def is_flop(typ: str) -> bool:
    return bool(FLOP_TYPE_RE.match(typ) or LATCH_RE.match(typ))


class Design:
    """Cells, models, loads and drivers of one netlist text (one module, or a top module with macro modules)."""

    def __init__(self, text: str, libcells: str) -> None:
        self.models: Dict[str, ag.CellModel] = {n: ag.CellModel(n, b) for n, _, b in ag.MOD_RE.findall(libcells)}
        self.diodes = sum(1 for m in PHYSICAL_RE.finditer(text) if m.group(2) == "diode")
        text = PHYSICAL_RE.sub("", text)
        cells, self.ties, port_alias = ag.elaborate(text)
        # an instance of a module of this netlist is expanded by elaborate(); any other non-Sky130-cell type is a black box
        modules = {m for m, _ in ag.NL_MODULE_RE.findall(text)}
        cells = {i: c for i, c in cells.items() if c.typ not in modules}
        self.macros = {i: c for i, c in cells.items() if not STD_CELL_RE.match(c.typ)}
        self.cells: Dict[str, Cell] = {i: c for i, c in cells.items() if i not in self.macros}
        self.cts: Set[str] = {i for i, c in self.cells.items() if c.typ.endswith("__core")}
        self.driver: Dict[str, Pin] = {}
        self.loads: Dict[str, List[Pin]] = {}
        for inst, c in cells.items():
            # a macro pin counts as a load: a walk only sees nets that a standard cell drives, so it is an input there
            outs = set() if inst in self.macros else set(self.ports_of(inst)[1])
            for pin, net in c.pins.items():
                for bit in self.bits(net):
                    if pin in outs:
                        self.driver[bit] = (inst, pin)
                    else:
                        self.loads.setdefault(bit, []).append((inst, pin))
        self.ports = self._top_outputs(text)
        # net -> the net that drives it: `assign` of the top module and of a macro module on one of its output ports
        self.alias: Dict[str, str] = dict(port_alias)
        self._aliases(text)

    @staticmethod
    def bits(net: str) -> List[str]:
        return [n for n in net.strip("{}").split(",") if n] if net.startswith("{") else [net]

    def ports_of(self, inst: str) -> Tuple[List[str], List[str]]:
        """(inputs, outputs).  The Liberty gives no model for a clock gate, so its connected pins stand for its ports."""
        c = self.cells[inst]
        if CLOCK_GATE_RE.match(c.typ) and c.typ.replace("__core", "") not in self.models:
            return [p for p in c.pins if p != "GCLK"], [p for p in c.pins if p == "GCLK"]
        m = self.model(c.typ)
        return m.inputs, m.outputs

    def model(self, typ: str) -> ag.CellModel:
        m = self.models.get(typ.replace("__core", ""))
        if m is None:
            raise CensusError(f"no Liberty model for cell type {typ}")
        return m

    @staticmethod
    def _top_body(text: str) -> str:
        mods = dict(ag.NL_MODULE_RE.findall(text))
        used = {m for m in mods for body in mods.values() if re.search(rf"^\s*{re.escape(m)}\s+\S+\s*\(", body, re.M)}
        tops = [b for n, b in mods.items() if n not in used]
        return tops[0] if len(tops) == 1 else text

    def _top_outputs(self, text: str) -> Set[str]:
        out: Set[str] = set()
        for msb, lsb, name in OUTPUT_RE.findall(self._top_body(text)):
            n = norm(name)
            out.update([f"{n}[{i}]" for i in range(int(lsb), int(msb) + 1)] if msb else [n])
        return out

    def _aliases(self, text: str) -> None:
        for dst, src in ag.NL_ALIAS_RE.findall(self._top_body(text)):
            d, s = norm(dst), norm(src)
            self.alias[d] = s
            self.loads.setdefault(s, []).extend(self.loads.get(d, ()))
            if d in self.ports:
                self.ports.add(s)

    def all_pins(self) -> List[Pin]:
        return [(i, p) for i in self.cells for ports in self.ports_of(i) for p in ports]

    def unmodelled(self) -> Set[str]:
        """Cells that the cut cannot wrap: clock gates with no function in the Liberty."""
        return {i for i, c in self.cells.items() if c.typ.replace("__core", "") not in self.models}

    def out_pin(self, inst: str, pin: str) -> str:
        """The output buffer of a buffer cell reads the input buffer, so its source names an input pin of the cell."""
        m = self.model(self.cells[inst].typ)
        return m.outputs[0] if pin in m.inputs and len(m.outputs) == 1 else pin


# ---- the cut ------------------------------------------------------------------------------------------------------------------


def buffer_pairs(blif: str) -> List[Buffer]:
    """(output, input) of every pin buffer of `cut_raw.blif`."""
    out = []
    for m in re.finditer(r"^\.gate \\?\$_BUF_ (.*)$", blif.replace("\\\n", " "), re.M):
        conn = dict(x.split("=", 1) for x in m.group(1).split())
        out.append(Buffer(conn["Y"], conn["A"]))
    return out


def buffer_pin(cut: Design, b: Buffer) -> Optional[Pin]:
    """The cell pin that one pin buffer stands for, or None."""
    m = SITE_RE.match(b.site)
    if m and m.group(1) in cut.cells:
        return m.group(1), m.group(2)
    m = SITE_RE.match(b.source)
    if m and m.group(1) in cut.cells:
        return m.group(1), cut.out_pin(m.group(1), m.group(2))
    # the source is a constant (tie cell, constant core output): the site carries the name of the net or of the port
    name = b.site[len("u_dut.") :] if b.site.startswith("u_dut.") else b.site
    name = cut.alias.get(name, name)
    if name in cut.driver:
        return cut.driver[name]
    if "." not in name:
        return None
    inst, pin = name.rsplit(".", 1)
    if inst in cut.cells:
        c = cut.cells[inst]
        if pin in cut.ports_of(inst)[1]:
            return inst, pin
        return cut.driver.get(c.pins.get(pin, ""))
    if inst in cut.macros:  # a constant on a macro pin: the cut names the site after the pin, with the bit of a bus
        m = re.match(r"(\w+)(?:\[(\d+)\])?$", pin)
        bits = cut.bits(cut.macros[inst].pins.get(m.group(1), "")) if m else []
        index = int(m.group(2) or 0) if m else 0
        return cut.driver.get(bits[len(bits) - 1 - index]) if index < len(bits) else None
    return None


def map_buffers(cut: Design, blif: str) -> Dict[Pin, Buffer]:
    """One pin buffer for every wrapped pin of the cut netlist: clock pins and clock-tree cells have none."""
    pins: Dict[Pin, Buffer] = {}
    for b in buffer_pairs(blif):
        p = buffer_pin(cut, b)
        if p is None or p in pins:
            raise CensusError(f"pin buffer {b.site} <- {b.source}: {'no cell pin' if p is None else 'second buffer of ' + str(p)}")
        pins[p] = b
    skip = cut.cts | cut.unmodelled()
    want = {(i, p) for i, p in cut.all_pins() if p not in CLOCK_PINS and i not in skip}
    missing, extra = want - set(pins), set(pins) - want
    if missing or extra:
        raise CensusError(f"{len(missing)} cell pins with no pin buffer, e.g. {sorted(missing)[:3]}; "
                          f"{len(extra)} buffers for no wrapped pin, e.g. {sorted(extra)[:3]}")
    return pins


# ---- the exclusions, read from the two netlists --------------------------------------------------------------------------------


def exclusions_from_diff(full: Design, cut: Design) -> Tuple[Set[str], Set[str]]:
    """(excluded flops, hold-masked flops): what netlist_prep.py changed.  Any other difference is an error."""
    excluded: Set[str] = set()
    masked: Set[str] = set()
    bad: List[str] = []
    extra = set(cut.cells) - set(full.cells)
    for inst, c in full.cells.items():
        k = cut.cells.get(inst)
        flop = is_flop(c.typ)
        if k is None:
            (excluded.add(inst) if flop else bad.append(inst))
            continue
        if k.typ.replace("__core", "") != c.typ.replace("__core", ""):
            bad.append(inst)
        elif k.pins != c.pins:
            d, q = k.pins.get("D"), k.pins.get("Q")
            if flop and d == "1'b0" and {**k.pins, "D": c.pins.get("D")} == c.pins:
                masked.add(inst)
            elif flop and d is not None and d == q:
                excluded.add(inst)
            else:
                bad.append(inst)
    if bad or extra:
        raise CensusError(f"the cut netlist and the full netlist differ in {len(bad)} cells (e.g. {bad[:3]}) "
                          f"and {len(extra)} cells exist only in the cut netlist")
    return excluded, masked


# ---- classes ------------------------------------------------------------------------------------------------------------------


def sinks(full: Design, inst: str, pin: str, excluded: Set[str], masked: Set[str]) -> Set[str]:
    """What the fault effect at one pin can reach, through combinational cells: capture pins, clock, reset, port, macro."""

    def leaf(i: str, p: str) -> Optional[str]:
        """The sink class of one load pin, or None for a combinational cell that the walk goes through."""
        if i in full.macros:
            return "clock" if MACRO_CLOCK_RE.match(p) else "macro input"
        typ = full.cells[i].typ.replace("__core", "")
        if CLOCK_GATE_RE.match(typ):
            return "clock"
        if not is_flop(typ):
            return None
        if p in CLOCK_PINS:
            return "clock"
        if p in RESET_PINS:
            return "excluded reset" if i in excluded else "reset"
        if i in excluded:
            return "excluded"
        return "masked" if i in masked and p == "D" else f"kept flop {p}"

    found: Set[str] = set()
    seen: Set[str] = set()
    stack: List[str] = []

    def through(i: str) -> None:
        c = full.cells[i]
        stack.extend(c.pins[o] for o in full.ports_of(i)[1] if o in c.pins)

    def visit(i: str, p: str) -> None:
        kind = leaf(i, p)
        if kind is None:
            through(i)
        else:
            found.add(kind)

    c = full.cells[inst]
    if pin in full.ports_of(inst)[1]:
        stack.extend([c.pins[pin]] if pin in c.pins else [])
    else:
        visit(inst, pin)
    while stack:
        net = stack.pop()
        if net in seen:
            continue
        seen.add(net)
        if net in full.ports:
            found.add("port")
        for i, p in full.loads.get(net, ()):
            visit(i, p)
    return found


def classify(full: Design, cut_cts: Set[str], inst: str, pin: str, excluded: Set[str], masked: Set[str]) -> Tuple[str, str]:
    """(class, detail) of a site that the cut does not keep.  Capture at an excluded flop goes before a masked capture."""
    if inst in cut_cts:
        return "clock-or-reset", "clock tree cell"
    if CLOCK_GATE_RE.match(full.cells[inst].typ):
        return "clock-or-reset", "clock gate cell"
    if pin in CLOCK_PINS:
        return "clock-or-reset", "clock pin"
    if inst in excluded:
        return "excluded-flop-capture", "pin of an excluded flop"
    if inst in masked and pin == "D":
        return "hold-masked-capture", "D pin of a hold-masked flop"
    s = sinks(full, inst, pin, excluded, masked)
    if "excluded" in s:
        return "excluded-flop-capture", "reaches an excluded flop"
    if "masked" in s:
        return "hold-masked-capture", "reaches a hold-masked D pin"
    if "excluded reset" in s:
        return "clock-or-reset", "reset of an excluded flop"
    if not s:
        return "truly-unconnected", "no load"
    if s <= {"clock", "reset"}:
        return "clock-or-reset", " and ".join(sorted(s))
    return "other", "reaches " + ", ".join(sorted(s))


class Census(NamedTuple):
    full: Design
    cut: Design
    excluded: Set[str]
    masked: Set[str]
    buffers: Dict[Pin, Buffer]
    rows: List[Dict[str, str]]  # one per site that is not kept
    summary: Dict


def census(cut_dir: Path, full_netlists: Sequence[Path], cpu_prefix: str = "u_cpu.", buf_count: Optional[int] = None) -> Census:
    cut_dir = Path(cut_dir)
    libcells = (cut_dir / "libcells.v").read_text()
    cut = Design((cut_dir / "netlist_cellpin.v").read_text(errors="replace"), libcells)
    full = Design("\n".join(Path(p).read_text(errors="replace") for p in full_netlists), libcells)
    excluded, masked = exclusions_from_diff(full, cut)

    buffers = map_buffers(cut, (cut_dir / "cut_raw.blif").read_text())
    if buf_count is not None and buf_count != len(buffers):
        raise CensusError(f"Yosys counts {buf_count} pin buffers, the BLIF has {len(buffers)}")
    pin_of_site = {b.site: p for p, b in buffers.items()}
    listed_names = (cut_dir / "cut_sites.txt").read_text().split()
    listed: Set[Pin] = set()
    for name in listed_names:
        p = pin_of_site.get(name)
        if p is None or p in listed:
            raise CensusError(f"cut_sites.txt: {name} is {'not a pin buffer of the cut' if p is None else 'listed twice'}")
        listed.add(p)

    universe = full.all_pins()
    counts = {c: {"all": 0, "cpu": 0, "rest": 0} for c in CLASSES}
    rows: List[Dict[str, str]] = []
    moved = 0  # listed sites that are not kept: their wiring in the cut is not the netlist's
    for inst, pin in universe:
        p = (inst, pin)
        dom = "cpu" if inst.startswith(cpu_prefix) else "rest"
        rewired = inst in excluded or (inst in masked and pin == "D")
        if p in listed and not rewired:
            cls, detail = "kept", ""
        else:
            cls, detail = classify(full, cut.cts, inst, pin, excluded, masked)
            moved += p in listed
            buf = buffers.get(p)
            rows.append({"site": buf.site if buf else f"u_dut.{inst}.cvtpin_{pin}", "inst": inst, "pin": pin, "class": cls,
                         "detail": detail, "listed": str(int(p in listed)), "net": buf.site if buf else "-"})
        counts[cls]["all"] += 1
        counts[cls][dom] += 1

    total = len(universe)
    kept = len(listed_names) - moved
    dropped = len(rows)
    if kept + dropped != total or counts["kept"]["all"] != kept or len(set(universe)) != total:
        raise CensusError(f"sum check failed: kept {kept} + dropped {dropped} != total {total}")
    summary = {"total": total, "kept": kept, "dropped": dropped, "listed": len(listed_names), "listed_not_kept": moved,
               "classes": counts, "excluded_flops": len(excluded), "hold_masked_flops": len(masked),
               "pin_buffers": len(buffers), "physical_diode_cells": full.diodes}
    return Census(full, cut, excluded, masked, buffers, rows, summary)


def write(c: Census, out: Path) -> None:
    cols = ("site", "inst", "pin", "class", "detail", "listed", "net")
    lines = ["\t".join(cols)] + ["\t".join(r[k] for k in cols) for r in c.rows]
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "cut_dropped.tsv").write_text("\n".join(lines) + "\n")
    details: Dict[str, int] = {}
    for r in c.rows:
        k = f"{r['class']}: {r['detail']}"
        details[k] = details.get(k, 0) + 1
    (Path(out) / "cut_site_census.json").write_text(json.dumps({**c.summary, "details": details}, indent=1))


def table(summary: Dict) -> str:
    lines = [f"{'class':<24}{'all':>10}{'cpu':>10}{'rest':>10}"]
    lines += [f"{k:<24}{v['all']:>10}{v['cpu']:>10}{v['rest']:>10}" for k, v in summary["classes"].items()]
    lines.append(f"sum check: kept {summary['kept']} + dropped {summary['dropped']} = total {summary['total']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut-dir", required=True)
    ap.add_argument("--full-netlist", action="append", required=True)
    ap.add_argument("--out", help="default: the cut directory")
    ap.add_argument("--cpu-prefix", default="u_cpu.")
    a = ap.parse_args(argv)
    try:
        c = census(Path(a.cut_dir), [Path(p) for p in a.full_netlist], a.cpu_prefix)
    except CensusError as e:
        print(f"ERROR: {e}")
        return 2
    write(c, Path(a.out or a.cut_dir))
    print(table(c.summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
