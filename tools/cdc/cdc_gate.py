#!/usr/bin/env python3
"""Turn a raw cdc_snitch report into a meaningful pass/fail CDC gate.

cdc_snitch classifies a register BAD when its data combines more than one
clock domain.  On this SoC that raw verdict is unusable as a gate: the tool
models every top-level input port as its own clock domain, cannot tell a
clock-gate output from its source clock, and cannot express a qualified
crossing (an async FIFO, a 2-phase handshake).  The 2026-08-02 baseline was
BAD=16233, of which 15962 are pure modelling artifacts.

This script re-derives the verdict:

  1. canonicalize every source domain    (clock aliases, reset ports, buses)
  2. a register is still BAD only if >= 2 distinct canonical domains remain
  3. match the residue against explicit, justified waivers
  4. fail if anything is left unwaived -- or if a waiver matched nothing
  5. fail if a `required_synchronisers` entry matched no register that
     cdc_snitch classified CDC (a synchroniser that was removed or bypassed).
     An entry with `same_domain_ok: true` also accepts a register that cdc_snitch
     classified OK1 and that carries magic_cdc, for a crossing whose two faces
     are one net in the netlist under analysis (see cdc_config.yml)

Step 4's second half matters as much as the first: a waiver that stops
matching is either a fixed bug whose waiver should go, or a renamed signal
whose crossing is no longer being checked.  Both are failures.

Config format and the rationale for each rule: tools/cdc/cdc_config.yml
Usage:  cdc_gate.py <report> [-c config] [--json out] [-v]
        cdc_gate.py --yosys-ties <top> [-c config]     (functional view, used by run_cdc.sh)
Exit:   0 = clean, 1 = unwaived BAD or stale waiver, 2 = bad usage/parse
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

# cdc_snitch writes:  "<stat> <magic?> <bit> <name> clk <clk> inputs ( <doms> )"
# `magic` is an empty field when absent, so the separator collapses to two
# spaces -- hence the optional group rather than a fixed column count.
_LINE_RE = re.compile(
    r"^(?P<stat>OK1|CDC|OKX|BAD)\s+(?P<magic>magic\s+)?"
    r"(?P<bit>\d+)\s+(?P<name>\S+)\s+clk\s+(?P<clk>\S+)\s+"
    r"inputs \((?P<inputs>.*)\)\s*$"
)
# Each input entry is summarize()d as "<count> x <domain>".
_DOM_RE = re.compile(r"^\s*\d+\s+x\s+")
# Bit-selects on a port name: apb_paddr_i[3] -> apb_paddr_i
_BITSEL_RE = re.compile(r"\[\d+\]$")
# A trace line of a BAD register that names a source flip-flop and its clock.
_TREE_RE = re.compile(r"^  tree \d+ from \d+ clk (?P<dom>\S+) name (?P<name>\S+)\s*$")

_VALID_KINDS = ("tool-limitation", "accepted-risk")
# The source name of a crossing for which the report names no flip-flop (class OKX).
_LONE = "(lone)"
# A port name that can be written into a yosys command without quoting.
_PORT_RE = re.compile(r"^[A-Za-z_]\w*$")


class ConfigError(Exception):
    pass


def load_config(path: Path) -> dict:
    try:
        import yaml
    except ImportError:  # pragma: no cover - environment problem, not logic
        raise ConfigError(
            "PyYAML is required to read the CDC gate config.\n"
            "  install with:  python3 -m pip install --user pyyaml"
        )
    with path.open() as fh:
        cfg = yaml.safe_load(fh) or {}

    if not cfg.get("clock_domains"):
        raise ConfigError("'clock_domains' must list the design's real clock domains")
    cfg.setdefault("domain_aliases", {})
    cfg.setdefault("reset_domains", [])
    cfg.setdefault("port_domains", {})
    cfg.setdefault("waivers", [])
    cfg.setdefault("required_synchronisers", [])
    cfg.setdefault("functional_ties", {})
    cfg.setdefault("guarded_domains", {})

    for dom, entries in cfg["guarded_domains"].items():
        # The guard refines a domain that `reset_domains` takes out of the count.
        if dom not in cfg["reset_domains"]:
            raise ConfigError(f"guarded domain '{dom}' is not listed under reset_domains")
        for i, entry in enumerate(entries):
            for field in ("source", "reason"):
                if not entry.get(field):
                    raise ConfigError(f"guarded_domains {dom} #{i} is missing field '{field}'")
            try:
                entry["_source_re"] = re.compile(entry["source"])
                entry["_dest_re"] = re.compile(entry.get("dest", ""))
            except re.error as exc:
                raise ConfigError(f"guarded_domains {dom} #{i} has an invalid regex: {exc}")
            # An unnamed source can only be permitted into a named register.
            if entry["_source_re"].search(_LONE) and not entry.get("dest"):
                raise ConfigError(f"guarded_domains {dom} #{i} permits a lone source without a 'dest'")

    for name, value in cfg["functional_ties"].items():
        if not _PORT_RE.match(str(name)) or value not in (0, 1):
            raise ConfigError(f"functional_ties: '{name}: {value}' must be a port name with 0 or 1")
        # A tie removes the port from the netlist, so it must not also be a clock or a mapped bus.
        if name in cfg["clock_domains"] or name in cfg["port_domains"]:
            raise ConfigError(f"functional_ties: '{name}' is also a clock domain or a port domain")

    for i, rs in enumerate(cfg["required_synchronisers"]):
        for field in ("id", "dest", "reason"):
            if not rs.get(field):
                raise ConfigError(f"required_synchronisers #{i} is missing field '{field}'")
        try:
            rs["_dest_re"] = re.compile(rs["dest"])
        except re.error as exc:
            raise ConfigError(f"required synchroniser '{rs['id']}' has an invalid 'dest': {exc}")

    seen_ids = set()
    for i, w in enumerate(cfg["waivers"]):
        for field in ("id", "kind", "dest", "reason", "ref"):
            if not w.get(field):
                raise ConfigError(f"waiver #{i} is missing required field '{field}'")
        if w["id"] in seen_ids:
            raise ConfigError(f"duplicate waiver id '{w['id']}'")
        seen_ids.add(w["id"])
        if w["kind"] not in _VALID_KINDS:
            raise ConfigError(
                f"waiver '{w['id']}' has kind '{w['kind']}'; expected one of {_VALID_KINDS}"
            )
        # An accepted risk without a tracking issue is just an excuse.
        if w["kind"] == "accepted-risk" and not w.get("bead"):
            raise ConfigError(
                f"waiver '{w['id']}' is kind 'accepted-risk' and must name a tracking bead"
            )
        try:
            w["_dest_re"] = re.compile(w["dest"])
        except re.error as exc:
            raise ConfigError(f"waiver '{w['id']}' has an invalid 'dest' regex: {exc}")
    return cfg


def yosys_ties(cfg: dict, top: str) -> str:
    """Yosys commands that hold each `functional_ties` port of `top` at its functional value.

    Empty without ties. The commands run after `read_verilog` and before the flatten and optimise script, so the muxes
    and latches that the port controls fold away. Yosys stops with an error on a port name that does not exist."""
    if not cfg["functional_ties"]:
        return ""
    # `proc` first: `connect` refuses a module that still holds processes.
    cmds = [f"hierarchy -top {top}", "proc", f"cd {top}"]
    for name, value in cfg["functional_ties"].items():
        cmds += [f"delete -input w:{name}", f"connect -set {name} 1'b{value}"]
    cmds.append("cd ..")
    return "; ".join(cmds) + ";"


def resolve_alias(dom: str, aliases: dict) -> str:
    """Follow the alias chain (cpu_gated_clk -> cpu_clk_i), guarding cycles."""
    seen = {dom}
    while dom in aliases:
        dom = aliases[dom]
        if dom in seen:
            raise ConfigError(f"domain_aliases contains a cycle at '{dom}'")
        seen.add(dom)
    return dom


def canonical_domains(raw_inputs: str, cfg: dict) -> set[str]:
    """Reduce cdc_snitch's raw input-domain list to real, distinct domains."""
    aliases = cfg["domain_aliases"]
    resets = set(cfg["reset_domains"])
    ports = cfg["port_domains"]

    clocks = set(cfg["clock_domains"])

    out: set[str] = set()
    for entry in raw_inputs.split(","):
        dom = _DOM_RE.sub("", entry).strip()
        if not dom:
            continue
        base = _BITSEL_RE.sub("", dom)  # collapse bus bits to the bus
        if base in resets or resolve_alias(base, aliases) in resets:
            continue  # a reset is not a clock domain (nor is an alias of one)
        if base in ports:
            out.add(resolve_alias(ports[base], aliases))
            continue
        canon = resolve_alias(dom, aliases)
        if canon in clocks:
            out.add(canon)
            continue
        # Not a declared clock, not a reset, not mapped: a top-level port that
        # cdc_snitch is modelling as a clock domain. Collapse its bits to the
        # bus and tag it, so a port artifact can never be misread as a real
        # clock crossing in the gate output.
        out.add("PORT:" + base)
    return out


def raw_domains(raw_inputs: str, cfg: dict) -> set[str]:
    """The source domains of a report line with aliases resolved, resets and ports kept."""
    names = (_DOM_RE.sub("", entry).strip() for entry in raw_inputs.split(","))
    return {resolve_alias(n, cfg["domain_aliases"]) for n in names if n}


def guard_crossing(reg: dict, cfg: dict, hits: set) -> str | None:
    """The guarded domain that `reg` crosses without permission, or None.

    A guarded domain is out of the domain count (`reset_domains`) only for what its entries name:
    into a functional clock, only the listed source flip-flops (optionally into listed destinations)
    or a magic_cdc synchroniser stage; out of a functional clock, only a magic_cdc stage."""
    clocks = set(cfg["clock_domains"])
    for dom, entries in cfg["guarded_domains"].items():
        if reg["magic"]:
            continue
        if reg["clk"] == dom:  # a functional domain read by the guarded domain
            if reg["raw"] & clocks:
                return dom
        elif reg["clk"] in clocks and dom in reg["raw"]:  # the guarded domain into a functional one
            sources = reg["sources"].get(dom)
            if not sources and reg["stat"] != "OKX":  # the domain's clock or a port used as data
                return dom
            for source in sources or [_LONE]:
                allowed = [
                    i for i, e in enumerate(entries)
                    if e["_source_re"].search(source) and e["_dest_re"].search(reg["name"])
                ]  # fmt: skip
                if not allowed:
                    return dom
                hits.update((dom, i) for i in allowed)
    return None


def _classified(path: Path, cfg: dict, counts: Counter, unparsed: list):
    """Yield one dict per classification line, with the source flip-flops of its trace lines."""
    reg = None
    for lineno, line in enumerate(path.open(), 1):
        if line.startswith("  "):
            tree = _TREE_RE.match(line)
            if tree and reg is not None:
                dom = resolve_alias(tree.group("dom"), cfg["domain_aliases"])
                reg["sources"].setdefault(dom, []).append(tree.group("name"))
            continue
        m = _LINE_RE.match(line)
        if not m:
            if line.split(" ", 1)[0] in ("OK1", "CDC", "OKX", "BAD"):
                unparsed.append((lineno, line.rstrip()))
            continue
        counts[m.group("stat")] += 1
        if reg is not None:
            yield reg
        reg = {
            "stat": m.group("stat"),
            "name": m.group("name"),
            "magic": bool(m.group("magic")),
            "clk": resolve_alias(m.group("clk"), cfg["domain_aliases"]),
            "inputs": m.group("inputs"),
            "sources": {},
        }
    if reg is not None:
        yield reg


def parse_report(path: Path, cfg: dict):
    counts = Counter()
    residue = []
    unparsed = []
    guard_hits: set = set()
    for reg in _classified(path, cfg, counts, unparsed):
        guarded = None
        if cfg["guarded_domains"] and reg["stat"] != "OK1":
            reg["raw"] = raw_domains(reg["inputs"], cfg)
            guarded = guard_crossing(reg, cfg, guard_hits)
        if reg["stat"] != "BAD" and guarded is None:
            continue
        doms = canonical_domains(reg["inputs"], cfg)
        if guarded is not None:
            # Both ends of the crossing count, also when every source is in the guarded domain.
            doms |= {guarded} | ({reg["clk"]} & set(cfg["clock_domains"]))
        if len(doms) < 2:
            counts["RESOLVED"] += 1
            continue
        residue.append({"name": reg["name"], "clk": reg["clk"], "domains": "+".join(sorted(doms))})
    cfg["_guard_hits"] = guard_hits
    return counts, residue, unparsed


def unused_guard_entries(cfg: dict) -> list[str]:
    """Guard entries that permitted nothing: as stale as a waiver that matches nothing."""
    return [
        f"{dom}: {entry['source']}"
        for dom, entries in cfg["guarded_domains"].items()
        for i, entry in enumerate(entries)
        if (dom, i) not in cfg.get("_guard_hits", set())
    ]


def cdc_register_names(path: Path) -> dict[str, str]:
    """Registers cdc_snitch saw as an intentional synchroniser stage, as {name: raw class}.

    CDC       = single-source crossing marked magic_cdc (the normal case).
    BAD+magic = a magic_cdc-marked register whose input cone cdc_snitch counted as more than one
                entry. cdc_snitch counts INPUT PINS of the cells in the cone (see
                Doc: tm:flow:cdc-snitch-poc and the reproducer in Doc: tm:ch:dft-architecture
                15.9), so a latch-launched (two pins: E and D) or any 2-input-logic-launched
                synchroniser can never classify CDC. Only entries that opt in with
                `latch_launched: true` may be satisfied by this second class.
    OK1+magic = a magic_cdc-marked register whose launch and capture clocks are one net. Only
                entries with `same_domain_ok: true` may be satisfied by this third class."""
    names = {}
    for line in path.open():
        if not line.startswith(("CDC", "BAD", "OK1")):
            continue
        m = _LINE_RE.match(line)
        if not m:
            continue
        if m.group("stat") == "CDC" or (
            m.group("stat") in ("BAD", "OK1") and m.group("magic")
        ):
            names[m.group("name")] = m.group("stat")
    return names


def missing_synchronisers(cdc_names, cfg):
    """`required_synchronisers` entries that matched no suitable register.

    The BAD/waiver machinery only notices a crossing that is both unsynchronised AND combined
    with another domain; a raw single-source sample classifies OKX, which never fails the gate.
    This is the positive check: the named synchronisers must still be there. By default only a
    CDC-classified register satisfies an entry; `latch_launched: true` additionally accepts a
    magic_cdc-marked register that cdc_snitch classed BAD, and `same_domain_ok: true` one that it
    classed OK1 (still never an unmarked or OKX one)."""
    def ok(rs, name, stat):
        return bool(rs["_dest_re"].search(name)) and (
            stat == "CDC"
            or (stat == "BAD" and rs.get("latch_launched") is True)
            or (stat == "OK1" and rs.get("same_domain_ok") is True)
        )

    return [
        rs for rs in cfg["required_synchronisers"]
        if not any(ok(rs, n, st) for n, st in cdc_names.items())
    ]


def apply_waivers(residue, cfg):
    hits = defaultdict(list)
    unwaived = []
    for item in residue:
        for w in cfg["waivers"]:
            if not w["_dest_re"].search(item["name"]):
                continue
            # An optional exact domain-set match stops a broad `dest` regex
            # from silently absorbing a NEW crossing on the same instance.
            if w.get("domains") and w["domains"] != item["domains"]:
                continue
            hits[w["id"]].append(item)
            break
        else:
            unwaived.append(item)
    return hits, unwaived


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("report", type=Path, nargs="?", help="cdc_snitch report (soc_top_cdc.txt)")
    ap.add_argument("--yosys-ties", metavar="TOP",
                    help="print the yosys commands for the functional ties of TOP, then exit")
    ap.add_argument(
        "-c",
        "--config",
        type=Path,
        default=Path(__file__).with_name("cdc_config.yml"),
        help="gate config (default: alongside this script)",
    )
    ap.add_argument("--json", type=Path, help="also write a machine-readable summary")
    ap.add_argument(
        "-v", "--verbose", action="store_true", help="list every waived register"
    )
    args = ap.parse_args(argv)

    if args.yosys_ties:
        try:
            print(yosys_ties(load_config(args.config), args.yosys_ties))
        except ConfigError as exc:
            print(f"ERROR: {args.config}: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.report is None:
        ap.error("the report argument is required")

    if not args.report.is_file():
        print(f"ERROR: report not found: {args.report}", file=sys.stderr)
        return 2
    try:
        cfg = load_config(args.config)
        counts, residue, unparsed = parse_report(args.report, cfg)
        absent = missing_synchronisers(cdc_register_names(args.report), cfg)
    except ConfigError as exc:
        print(f"ERROR: {args.config}: {exc}", file=sys.stderr)
        return 2

    hits, unwaived = apply_waivers(residue, cfg)
    stale = [w["id"] for w in cfg["waivers"] if not hits.get(w["id"])]
    stale += unused_guard_entries(cfg)
    risks = [w for w in cfg["waivers"] if w["kind"] == "accepted-risk" and hits.get(w["id"])]

    raw_bad = counts["BAD"]
    print("=" * 72)
    print("CDC gate — cdc_snitch report, after domain canonicalization")
    print("=" * 72)
    print(f"  report        : {args.report}")
    print(f"  config        : {args.config}")
    print()
    print(f"  OK1 (same domain)          : {counts['OK1']:>6}")
    print(f"  CDC (marked magic_cdc)     : {counts['CDC']:>6}")
    print(f"  OKX (unmarked, 1 source)   : {counts['OKX']:>6}")
    print(f"  BAD (raw, from cdc_snitch) : {raw_bad:>6}")
    print(f"    - modelling artifacts    : {counts['RESOLVED']:>6}"
          "   (reset pins, clock-gate aliases, per-bit buses)")
    print(f"    - waived                 : {sum(len(v) for v in hits.values()):>6}")
    print(f"    - UNWAIVED               : {len(unwaived):>6}")
    print()

    if unparsed:
        print(f"  !! {len(unparsed)} classification line(s) did not parse — "
              "the report format may have changed:")
        for lineno, text in unparsed[:5]:
            print(f"       {args.report.name}:{lineno}: {text[:100]}")
        print()

    if hits:
        print("Waivers applied:")
        for w in cfg["waivers"]:
            got = hits.get(w["id"])
            if not got:
                continue
            tag = "RISK" if w["kind"] == "accepted-risk" else "tool"
            print(f"  [{tag}] {w['id']:<38} {len(got):>5} register(s)   {w['ref']}")
            if args.verbose:
                for item in got:
                    print(f"           {item['name']}  ({item['domains']})")
        print()

    if risks:
        print("!! Accepted-risk waivers are ACTIVE — these are real gaps, not "
              "tool artifacts:")
        for w in risks:
            print(f"     {w['id']}  (tracked: {w['bead']})")
            print(f"       {' '.join(w['reason'].split())[:150]}")
        print()

    failed = False
    if unwaived:
        failed = True
        by_class = defaultdict(list)
        for item in unwaived:
            by_class[item["domains"]].append(item)
        print(f"FAIL: {len(unwaived)} unwaived cross-domain register(s), "
              f"{len(by_class)} class(es):")
        for dom, items in sorted(by_class.items(), key=lambda kv: -len(kv[1])):
            print(f"\n  {len(items):>5} register(s) combining: {dom}")
            for item in items[:6]:
                print(f"           {item['name']}   (clk {item['clk']})")
            if len(items) > 6:
                print(f"           ... and {len(items) - 6} more")
        print("\n  Each is either a real CDC defect, or a correct structure the "
              "tool\n  cannot express. Fix the former; add a justified waiver "
              "for the latter.")
        print()

    if stale:
        failed = True
        print("FAIL: stale waiver(s) — matched nothing in this report.")
        print("      A waiver that stops matching means the crossing it covered "
              "was\n      renamed, removed, or is no longer being checked. "
              "Re-confirm, don't\n      just delete:")
        for wid in stale:
            print(f"        {wid}")
        print()

    if absent:
        failed = True
        print("FAIL: required synchroniser(s) not found among the CDC-classified registers.")
        print("      The synchroniser was removed, bypassed, or renamed so that it no "
              "longer\n      carries (* magic_cdc *):")
        for rs in absent:
            print(f"        {rs['id']}  (dest {rs['dest']})")
            print(f"          {' '.join(rs['reason'].split())[:150]}")
        print()

    if not failed:
        print("PASS: no unwaived cross-domain registers; every waiver and every "
              "required synchroniser still matches.")

    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    "counts": dict(counts),
                    "raw_bad": raw_bad,
                    "resolved": counts["RESOLVED"],
                    "waived": {k: len(v) for k, v in hits.items()},
                    "unwaived": unwaived,
                    "stale_waivers": stale,
                    "missing_synchronisers": [rs["id"] for rs in absent],
                    "accepted_risks": [w["id"] for w in risks],
                    "pass": not failed,
                },
                indent=2,
            )
            + "\n"
        )
        print(f"  wrote {args.json}")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
