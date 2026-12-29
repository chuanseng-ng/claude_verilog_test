#!/usr/bin/env python3
"""A hard macro must be built with the parameter values that soc_top passes to its instance.

The SoC flows black-box a hard macro, so they ignore the parameters at the instance.
For every parameter of each macro this compares the value at every instance in rtl/ (or the RTL
default) with:
  - every macro flow config pnr/<pdk>/{cpu,gpu}/config*.json, with the pdk:: and scl:: blocks of its
    PDK and library resolved: SYNTH_PARAMETERS, else the RTL default;
  - the committed Sky130 CPU netlist: the PC after reset (RESET_PC), by simulation of the netlist.
A known mismatch needs a line in macro_param_expected_mismatch.txt. A line that no longer matches
fails.
The check fails closed. A use of a macro name that is not its declaration or an instance, a
positional parameter, a defparam, or a value that is not an integer literal that fits its width
is an error.
Exit 0: pass. Exit 1: mismatch or stale line.
Exit 2: an input could not be read or interpreted.

Doc: tm:mod:macro-param-check
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sky130_netlist_reset import NetlistError, reset_pc  # noqa: E402

SOC_TOP = "rtl/soc/soc_top.sv"
RTL_DIR = "rtl"
# Files under rtl/ that hold no HDL. Every other file is searched.
NOT_HDL = {".f", ".md", ".txt", ".hex", ".mem", ".upf", ".json", ".py"}
IDENT = r"(?:\\\S+\s|[A-Za-z_][\w$]*)"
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
    m = re.fullmatch(r"(\d+)?'[sS]?([bodhBODH])([0-9a-fA-F]+)", s)
    if m:
        value = int(m[3], {"b": 2, "o": 8, "d": 10, "h": 16}[m[2].lower()])
        if m[1] and value >> int(m[1]):
            raise InputError(f"literal does not fit its width: {text!r}")
        return value
    if re.fullmatch(r"\d+", s):
        return int(s)
    raise InputError(f"not an integer literal: {text!r}")


def _strip(text: str) -> str:
    """Source without comments and string contents."""

    def blank(m: re.Match[str]) -> str:
        if m[0].startswith('"'):
            return '""'
        return "\n" * m[0].count("\n") or " "

    return re.sub(r'"(?:\\.|[^"\\\n])*"|/\*.*?\*/|//[^\n]*', blank, text, flags=re.S)


def _source(root: Path, rel: str) -> str:
    path = root / rel
    if not path.is_file():
        raise InputError(f"missing file: {rel}")
    return _strip(path.read_text(encoding="utf-8"))


def _group(text: str, start: int, where: str) -> int:
    """Index after the parenthesis that closes the one at ``start``."""
    depth = 0
    for i in range(start, len(text)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if not depth:
            return i + 1
    raise InputError(f"{where}: unbalanced parentheses")


def _split(text: str) -> list[str]:
    """Split at the commas that are outside every bracket."""
    parts, depth, last = [], 0, 0
    for i, char in enumerate(text):
        depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(char, 0)
        if char == "," and not depth:
            parts.append(text[last:i])
            last = i + 1
    parts.append(text[last:])
    return [p.strip() for p in parts]


def rtl_defaults(root: Path, module: str) -> dict[str, int]:
    """Defaults of the header parameters of a macro module."""
    rel = MACRO_RTL[module]
    text = _source(root, rel)
    head = re.search(rf"\bmodule\s+{module}\b[^#(;]*(?:import[^;]*;\s*)*#\s*(?=\()", text)
    if not head:
        raise InputError(f"{rel}: no parameter list for module {module}")
    body = text[head.end() + 1 : _group(text, head.end(), rel) - 1]
    values = {}
    for part in _split(body):
        m = re.fullmatch(r"parameter\b[^=]*?\b(\w+)\s*=\s*(.+)", part, re.S)
        if not m:
            raise InputError(f"{rel}: cannot parse every parameter of {module}: {part!r}")
        values[m[1]] = literal(m[2])
    return values


def _overrides(body: str, where: str) -> dict[str, int]:
    """Named parameter overrides of one instance. A positional one is refused."""
    values = {}
    for part in _split(body) if body.strip() else []:
        m = re.fullmatch(r"\.(\w+)\s*\((.*)\)", part, re.S)
        if not m:
            raise InputError(f"{where}: not a named parameter override: {part!r}")
        values[m[1]] = literal(m[2])
    return values


def _instance(text: str, start: int, end: int, where: str) -> dict[str, int] | None:
    """Overrides of the instance whose module name is at text[start:end]; None for a declaration."""
    before = text[text.rfind("\n", 0, start) + 1 : start]
    if re.search(r"\b(?:module\s+(?:automatic\s+|static\s+)?|endmodule\s*:\s*)$", text[:start]):
        return None
    if before.lstrip().startswith("`define"):
        raise InputError(f"{where}: macro name in a `define")
    pos = end + len(text[end:]) - len(text[end:].lstrip())
    body = ""
    if text[pos : pos + 1] == "#":
        pos += 1 + len(text[pos + 1 :]) - len(text[pos + 1 :].lstrip())
        if text[pos : pos + 1] != "(":
            raise InputError(f"{where}: parameter override without parentheses")
        close = _group(text, pos, where)
        body, pos = text[pos + 1 : close - 1], close
    if not re.compile(rf"\s*{IDENT}\s*(?:\[[^\]]*\]\s*)*\(").match(text, pos):
        raise InputError(f"{where}: a use of the macro name that is not an instance")
    return _overrides(body, where)


def instance_params(root: Path) -> dict[str, list[tuple[str, dict[str, int]]]]:
    """Every instance of every macro under rtl/: module -> [(location, overrides)]."""
    found: dict[str, list[tuple[str, dict[str, int]]]] = {module: [] for module in MACRO_RTL}
    names = re.compile(r"(?<![\w$])(" + "|".join(MACRO_RTL) + r")(?![\w$])")
    for path in sorted((root / RTL_DIR).rglob("*")):
        if not path.is_file() or path.suffix in NOT_HDL:
            continue
        rel = path.relative_to(root).as_posix()
        text = re.sub(r"\\\r?\n", " ", _source(root, rel))  # a continued `define is one line
        if re.search(r"\bdefparam\b", text):
            raise InputError(f"{rel}: defparam is not interpreted")
        for m in names.finditer(text):
            where = f"{rel}:{text.count(chr(10), 0, m.start()) + 1}: {m[1]}"
            overrides = _instance(text, m.start(), m.end(), where)
            if overrides is not None:
                found[m[1]].append((where, overrides))
    for module, instances in found.items():
        if not any(where.startswith(SOC_TOP + ":") for where, _ in instances):
            raise InputError(f"{SOC_TOP}: no instance of {module}")
    return found


def expected_values(root: Path) -> dict[str, list[dict[str, int]]]:
    """module -> the parameter values of each of its instances."""
    result: dict[str, list[dict[str, int]]] = {}
    for module, instances in instance_params(root).items():
        defaults = rtl_defaults(root, module)
        result[module] = []
        for where, overrides in instances:
            unknown = sorted(set(overrides) - set(defaults))
            if unknown:
                raise InputError(f"{where} has no parameter {unknown[0]}")
            result[module].append({**defaults, **overrides})
    return result


def load_config(path: Path) -> dict[str, object]:
    """A LibreLane JSON config with the pdk:: and scl:: blocks of its PDK and library applied.

    As in LibreLane, a block that matches is merged where it stands, so a later key wins.
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise InputError(f"{path}: not a JSON object")
    keys = {"pdk::": "PDK", "scl::": "STD_CELL_LIBRARY"}
    result: dict[str, object] = {}

    def merge(block: dict[str, object]) -> None:
        for key, value in block.items():
            prefix = key[:5]
            if prefix not in keys:
                result[key] = value
                continue
            target = raw.get(keys[prefix])
            if not isinstance(target, str):
                raise InputError(f"{path}: {key} needs a top-level {keys[prefix]}")
            if not isinstance(value, dict):
                raise InputError(f"{path}: {key} is not an object")
            if fnmatch.fnmatch(target, key[5:]):
                merge(value)

    merge(raw)
    return result


def config_values(root: Path, path: Path) -> tuple[str, dict[str, int]]:
    """(module, built parameter values) of one macro flow config."""
    cfg = load_config(path)
    module = cfg.get("DESIGN_NAME")
    if not isinstance(module, str) or module not in MACRO_RTL:
        raise InputError(f"{path}: DESIGN_NAME {module!r} is not a macro that this check covers")
    values = rtl_defaults(root, module)
    items = cfg.get("SYNTH_PARAMETERS", [])
    if not isinstance(items, list):
        raise InputError(f"{path}: SYNTH_PARAMETERS is not a list")
    for item in items:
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
        macros = load_config(path).get("MACROS", {})
        if not isinstance(macros, dict):
            raise InputError(f"{path.relative_to(root)}: MACROS is not an object")
        for name in macros:
            if name not in MACRO_RTL and "sram" not in name:
                raise InputError(
                    f"{path.relative_to(root)}: hard macro {name} is not covered by this check"
                )


def mismatches(root: Path) -> tuple[list[tuple[str, str, int, int]], int]:
    """([(build, parameter, built value, instance value)], number of values compared)."""
    check_macro_list(root)
    found: dict[tuple[str, str, int, int], None] = {}
    count = 0
    expected = expected_values(root)
    for pattern in CONFIG_GLOBS:
        for path in sorted(root.glob(pattern)):
            module, values = config_values(root, path)
            rel = path.relative_to(root).as_posix()
            for name, value in values.items():
                count += 1
                for want in expected[module]:
                    if value != want[name]:
                        found[(rel, name, value, want[name])] = None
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
        for want in expected[module]:
            if value != want[name]:
                found[(rel, name, value, want[name])] = None
    return list(found), count


def read_expected(path: Path) -> list[tuple[str, str, int, int, str]]:
    """Rows of the expected-mismatch list."""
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
    """Report the mismatches against the expected list; return the exit code."""
    found, count = mismatches(root)
    rows = read_expected(expected)
    unused = list(rows)
    bad = 0
    for build, name, built, want in found:
        what = f"{build}: {name} is built as 0x{built:x}, an instance passes 0x{want:x}"
        row = next(
            (
                r
                for r in unused
                if r[:4] == (build, name, built, want)
                and r[4] in ("-", hashlib.sha256((root / build).read_bytes()).hexdigest())
            ),
            None,
        )
        if row:
            unused.remove(row)
            print(f"EXPECTED MISMATCH (known defect, see {expected.name}): {what}")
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
        f"macro parameters: {count} values compared, {len(found)} mismatches, "
        f"{len(rows) - len(unused)} expected, {bad} failures"
    )
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    """Command line entry."""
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
