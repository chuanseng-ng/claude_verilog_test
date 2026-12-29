#!/usr/bin/env python3
"""Reset PC of the RTL arm in a netlist-against-RTL proof of rv32i_cpu_top.

The value comes from SYNTH_PARAMETERS of a macro flow config. With --netlist, the PC after reset is
also read from the netlist and must be equal. The one exception is the committed netlist that
macro_param_expected_mismatch.txt pins by sha256. A value measured from the netlist is never used
without one of these two agreements.

  cpu_reset_pc.py [--netlist <netlist.v[.gz]>] [--config <config.json>]

stdout: the value as 8 hex digits. stderr: where the value came from.
Exit 0: pass. Exit 1: the netlist disagrees with the config.
Exit 2: an input could not be read or interpreted.

Doc: tm:mod:cpu-reset-pc
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_macro_params as macro  # noqa: E402
from sky130_netlist_reset import NetlistError, reset_pc  # noqa: E402

MODULE = "rv32i_cpu_top"
PARAM = "RESET_PC"
CONFIG = "pnr/sky130/cpu/config.json"


def config_reset_pc(root: Path, config: str = CONFIG) -> int:
    """RESET_PC that the macro flow of ``config`` builds (the RTL default if it sets none)."""
    path = root / config
    if not path.is_file():
        raise macro.InputError(f"missing file: {config}")
    module, values = macro.config_values(root, path)
    if module != MODULE:
        raise macro.InputError(f"{config}: DESIGN_NAME is {module}, not {MODULE}")
    return values[PARAM]


def _content(path: Path) -> bytes:
    data = path.read_bytes()
    return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data


def pinned_netlist(root: Path, netlist: Path, built: int, want: int) -> str | None:
    """Name of the listed netlist that ``netlist`` is a copy of, compressed or not; else None.

    The list line must name these two values, and the committed file must still have its sha256.
    """
    for build, name, row_built, row_want, digest in macro.read_expected(root / macro.EXPECTED):
        if build not in macro.NETLISTS or (name, row_built, row_want) != (PARAM, built, want):
            continue
        committed = root / build
        if (
            committed.is_file()
            and hashlib.sha256(committed.read_bytes()).hexdigest() == digest
            and _content(netlist) == _content(committed)
        ):
            return build
    return None


def resolve(root: Path, config: str, netlist: Path | None) -> tuple[int | None, str]:
    """(value for the RTL arm, explanation). The value is None if the netlist disagrees."""
    want = config_reset_pc(root, config)
    if netlist is None:
        return want, f"RESET PC 0x{want:x} from {config}; no netlist was checked"
    built = reset_pc(netlist)
    if built == want:
        return want, f"RESET PC 0x{want:x}: the netlist agrees with {config}"
    listed = pinned_netlist(root, netlist, built, want)
    if listed:
        return built, (
            f"RESET PC EXPECTED MISMATCH: the netlist resets to 0x{built:x}, {config} says "
            f"0x{want:x}. It is the old macro {listed} that {macro.EXPECTED} pins by sha256. "
            f"The RTL arm uses 0x{built:x}."
        )
    return None, (
        f"RESET PC FAIL: the netlist resets to 0x{built:x}, {config} says 0x{want:x}, and "
        f"{macro.EXPECTED} does not list this netlist."
    )


def main(argv: list[str] | None = None) -> int:
    """Command line entry."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument("--config", default=CONFIG, help="macro flow config, relative to the root")
    ap.add_argument("--netlist", type=Path, help="Sky130 netlist; its reset PC must agree")
    args = ap.parse_args(argv)
    try:
        value, message = resolve(args.root, args.config, args.netlist)
    except (macro.InputError, NetlistError, OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"RESET PC ERROR: {exc}", file=sys.stderr)
        return 2
    print(message, file=sys.stderr)
    if value is None:
        return 1
    print(f"{value:08x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
