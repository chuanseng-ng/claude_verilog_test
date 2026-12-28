#!/usr/bin/env python3
"""A hard macro must be built with the parameter values that soc_top passes to its instance.

The SoC flows black-box a hard macro, so they ignore the parameters at the instance. For every parameter of each
macro this compares the value at the instance in rtl/soc/soc_top.sv (or the RTL default) with:
  - every macro flow config pnr/<pdk>/{cpu,gpu}/config*.json: SYNTH_PARAMETERS, else the RTL
    default;
  - the committed Sky130 CPU netlist: the PC after reset (RESET_PC), by simulation of the netlist.
A known mismatch needs a line in macro_param_expected_mismatch.txt. A line that no longer matches fails.
Exit 0: pass. Exit 1: mismatch or stale line. Exit 2: an input could not be read.

Doc: tm:mod:macro-param-check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sky130_netlist_reset import NetlistError, reset_pc  # noqa: E402

SOC_TOP = "rtl/soc/soc_top.sv"
MACRO_RTL = {"rv32i_cpu_top": "rtl/cpu/rv32i_cpu_top.sv", "gpu_top": "rtl/gpu/gpu_top.sv"}
NETLISTS = {"pnr/sky130/cpu/macro/rv32i_cpu_top.nl.v.gz": ("rv32i_cpu_top", "RESET_PC", reset_pc)}
CONFIG_GLOBS = ("pnr/*/cpu/config*.json", "pnr/*/gpu/config*.json")
SOC_CONFIG_GLOB = "pnr/*/soc/config*.json"
EXPECTED = "tools/verif/macro_param_expected_mismatch.txt"


class InputError(Exception):
    """An input is missing or cannot be parsed."""


def literal(text: str) -> int:
    """Value of a Verilog integer literal. Expressions and names are refused."""
    s = text.strip().replace("_", "")
    m = re.fullmatch(r"(?:\d+)?'[sS]?([bodhBODH])([0-9a-fA-F]+)", s)
    if m:
        return int(m[2], {"b": 2, "o": 8, "d": 10, "h": 16}[m[1].lower()])
    if re.fullmatch(r"\d+", s):
        return int(s)
    raise InputError(f"not an integer literal: {text!r}")


def _source(root: Path, rel: str) -> str:
    path = root / rel
    if not path.is_file():
        raise InputError(f"missing file: {rel}")
    return re.sub(r"/\*.*?\*/|//[^\n]*", " ", path.read_text(encoding="utf-8"), flags=re.S)


def rtl_defaults(root: Path, module: str) -> dict[str, int]:
    text = _source(root, MACRO_RTL[module])
    head = re.search(
        rf"\bmodule\s+{module}\b[^#(;]*(?:import[^;]*;\s*)*#\s*\((.*?)\)\s*\(", text, re.S
    )
    if not head:
        raise InputError(f"{MACRO_RTL[module]}: no parameter list for module {module}")
    found = re.findall(
        r"\bparameter\b[^=,]*?\b(\w+)\s*=\s*([^,]+?)\s*(?=,\s*parameter\b|$)", head[1].strip(), re.S
    )
    if len(found) != len(re.findall(r"\bparameter\b", head[1])):
        raise InputError(f"{MACRO_RTL[module]}: cannot parse every parameter of {module}")
    return {name: literal(value) for name, value in found}


def instance_params(root: Path, module: str) -> dict[str, int]:
    text = _source(root, SOC_TOP)
    found = re.findall(rf"\b{module}\b\s*(?:#\s*\(((?:[^()]|\([^()]*\))*)\)\s*)?u_\w+\s*\(", text)
    if len(found) != 1:
        raise InputError(f"{SOC_TOP}: expected one instance of {module}, found {len(found)}")
    pairs = re.findall(r"\.(\w+)\s*\(([^()]*)\)", found[0])
    if len(pairs) != found[0].count("."):
        raise InputError(f"{SOC_TOP}: cannot parse the parameters at {module}: {found[0]!r}")
    return {name: literal(value) for name, value in pairs}


def expected_values(root: Path, module: str) -> dict[str, int]:
    values = rtl_defaults(root, module)
    for name, value in instance_params(root, module).items():
        if name not in values:
            raise InputError(f"{SOC_TOP}: {module} has no parameter {name}")
        values[name] = value
    return values


def config_values(root: Path, path: Path) -> tuple[str, dict[str, int]] | None:
    """(module, built parameter values) of one macro flow config, or None for another design."""
    cfg = json.loads(path.read_text(encoding="utf-8"))
    module = cfg.get("DESIGN_NAME")
    if module not in MACRO_RTL:
        return None
    values = rtl_defaults(root, module)
    for item in cfg.get("SYNTH_PARAMETERS") or []:
        name, _, value = str(item).partition("=")
        if name not in values:
            raise InputError(
                f"{path}: SYNTH_PARAMETERS names {name!r}, not a parameter of {module}"
            )
        values[name] = literal(value)
    return module, values


def check_macro_list(root: Path) -> None:
    """Every non-SRAM macro of an SoC config must be covered by MACRO_RTL."""
    for path in sorted(root.glob(SOC_CONFIG_GLOB)):
        for name in json.loads(path.read_text(encoding="utf-8")).get("MACROS", {}):
            if name not in MACRO_RTL and "sram" not in name:
                raise InputError(
                    f"{path.relative_to(root)}: hard macro {name} is not covered by this check"
                )


def mismatches(root: Path) -> tuple[list[tuple[str, str, int, int]], int]:
    """([(build, parameter, built value, instance value)], number of values compared)."""
    check_macro_list(root)
    found, count = [], 0
    for pattern in CONFIG_GLOBS:
        for path in sorted(root.glob(pattern)):
            built = config_values(root, path)
            if built is None:
                continue
            module, values = built
            for name, want in expected_values(root, module).items():
                count += 1
                if values[name] != want:
                    found.append((path.relative_to(root).as_posix(), name, values[name], want))
    if not count:
        raise InputError("no macro flow config found")
    for rel, (module, name, measure) in NETLISTS.items():
        if not (root / rel).is_file():
            raise InputError(f"missing committed netlist: {rel}")
        try:
            value = measure(root / rel)
        except NetlistError as exc:
            raise InputError(f"{rel}: {exc}") from exc
        count += 1
        want = expected_values(root, module)[name]
        if value != want:
            found.append((rel, name, value, want))
    return found, count


def read_expected(path: Path) -> list[tuple[str, str, int, int, str]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        fields = line.split("#", 1)[0].split()
        if not fields:
            continue
        if len(fields) != 5:
            raise InputError(f"{path.name}: expected 5 fields: {line!r}")
        build, name, built, want, digest = fields
        if build in NETLISTS and not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise InputError(
                f"{path.name}: a netlist line needs the sha256 of the netlist: {build}"
            )
        rows.append((build, name, int(built, 0), int(want, 0), digest))
    return rows


def run(root: Path, expected: Path) -> int:
    found, count = mismatches(root)
    rows = read_expected(expected)
    unused = list(rows)
    bad = 0
    for build, name, built, want in found:
        what = f"{build}: {name} is built as 0x{built:x}, soc_top passes 0x{want:x}"
        for row in unused:
            digest_ok = (
                row[4] == "-" or row[4] == hashlib.sha256((root / build).read_bytes()).hexdigest()
            )
            if row[:4] == (build, name, built, want) and digest_ok:
                unused.remove(row)
                print(f"EXPECTED MISMATCH (known defect, see {expected.name}): {what}")
                break
        else:
            bad += 1
            print(f"FAIL: {what}")
    for build, name, built, want, _ in unused:
        bad += 1
        print(
            f"FAIL: stale line in {expected.name}: {build} {name} 0x{built:x} 0x{want:x}. "
            "The mismatch or the file changed. Remove or correct the line."
        )
    print(
        f"macro parameters: {count} values compared, {len(found)} mismatches, {len(rows) - len(unused)} expected, "
        f"{bad} failures"
    )
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument(
        "--expected", type=Path, help="expected-mismatch list (default: the one in the tree)"
    )
    args = ap.parse_args(argv)
    try:
        return run(args.root, args.expected or args.root / EXPECTED)
    except (InputError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
