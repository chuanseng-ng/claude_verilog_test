#!/usr/bin/env python3
"""Prove that the boot_rom gate netlist of a layout build holds the boot image, word for word.

Reference: rtl/soc/boot_rom.sv in the simulation arm, pre-loaded by $readmemh from the hex file, so
that Yosys reads the image itself and not the generated constants. Device: module boot_rom of an
sv2v output of the flow (make -C pnr sky130-soc-sv2v), synthesised by Yosys to gates. Yosys proves
the two sequentially equivalent on every bit that an output reads, which covers all 1024 words.

Negative control: the same proof with one bit of one constant changed must fail.

With --liberty the netlist is mapped to the cells of that library; without it, to generic gates.

Exit 0 = proved and the control failed as it must, 1 = a proof gave the wrong verdict,
2 = a file or a tool is missing.

Doc: ds:ch:mod-boot
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEX = ROOT / "sw/bootrom/prebuilt/boot_rom.hex"
NETLIST = ROOT / "pnr/sky130/soc/soc_top_sv2v.v"
RTL = ("rtl/soc/axi_pkg.sv", "rtl/soc/soc_addr_map_pkg.sv", "rtl/soc/boot_rom.sv")
CONSTANT = re.compile(r"(32'h)([0-9a-f]{8})")
UNPROVEN = re.compile(r"Unproven \$equiv \S+ (\\\S+(?: \[\d+\])?)")
# The byte offset bits of the read address. No output reads them, so synthesis removes them.
UNREAD = {"\\r_addr_q_gold [0]", "\\r_addr_q_gold [1]"}


def flip_one_bit(netlist: str) -> str:
    """Return `netlist` with bit 0 of the first non-zero word of boot_rom_image changed."""
    start = netlist.index("module boot_rom_image")
    end = netlist.index("endmodule", start)
    for hit in CONSTANT.finditer(netlist, start, end):
        value = int(hit.group(2), 16)
        if value:
            return netlist[: hit.start(2)] + f"{value ^ 1:08x}" + netlist[hit.end(2) :]
    raise ValueError("module boot_rom_image has no non-zero constant")


def script(gold: Path, gate: Path, liberty: Path | None) -> str:
    """Return the Yosys script of one equivalence proof."""
    cells = f"read_liberty -ignore_miss_func {liberty}; " if liberty else ""
    mapping = f"dfflibmap -liberty {liberty}; abc -liberty {liberty}; " if liberty else ""
    return "; ".join(
        [
            f"read_verilog {gold}",
            "hierarchy -top boot_rom",
            "proc; flatten; memory; opt_clean",
            "rename -top gold",
            "design -stash gold",
            f"read_verilog -defer {gate}",
            "hierarchy -top boot_rom",
            f"synth -flatten -nofsm -top boot_rom; {mapping}opt_clean -purge",
            "rename -top gate",
            "design -stash gate",
            "design -copy-from gold -as gold gold",
            "design -copy-from gate -as gate gate",
            f"{cells}equiv_make gold gate equiv",
            "hierarchy -top equiv; flatten; async2sync; opt_clean",
            "equiv_simple -seq 2; equiv_induct -seq 2",
            "equiv_status",
        ]
    )


def preload(source: str, hexfile: Path) -> str:
    """Return the reference Verilog with `hexfile` as the default of MEM_INIT_FILE."""
    default = 'parameter MEM_INIT_FILE = "";'
    if source.count(default) != 1:
        raise ValueError(f"the sv2v reference has no single '{default}'")
    return source.replace(default, f'parameter MEM_INIT_FILE = "{hexfile}";')


def prove(yosys: str, work: Path, name: str, text: str) -> tuple[set[str] | None, str]:
    """Run one Yosys script; return (names of the unproven bits, log). None: no verdict."""
    path = work / f"{name}.ys"
    path.write_text(text.replace("; ", "\n") + "\n")
    run = subprocess.run([yosys, "-s", str(path)], capture_output=True, text=True, check=False)
    log = run.stdout + run.stderr
    (work / f"{name}.log").write_text(log)
    if run.returncode or "Of those cells" not in log:
        return None, log
    status = log[log.rindex("Of those cells") :]
    return set(UNPROVEN.findall(status)), log


def main(argv: list[str] | None = None) -> int:
    """Run the proof and its control; return the exit code."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--netlist", type=Path, default=NETLIST, help="sv2v output of the flow")
    ap.add_argument("--hex", type=Path, default=HEX)
    ap.add_argument("--liberty", type=Path, help="map the netlist to this cell library")
    ap.add_argument("--workdir", type=Path, help="keep the scripts and logs here")
    ap.add_argument("--yosys", default=os.environ.get("YOSYS", "yosys"))
    ap.add_argument("--sv2v", default=os.environ.get("SV2V", "sv2v"))
    args = ap.parse_args(argv)
    missing = [str(p) for p in (args.netlist, args.hex, args.liberty) if p and not p.is_file()]
    missing += [tool for tool in (args.yosys, args.sv2v) if not shutil.which(tool)]
    if missing:
        print(f"ERROR: missing: {', '.join(missing)}", file=sys.stderr)
        return 2
    words = args.hex.read_text().split()
    if len(words) != 1024:
        print(f"ERROR: {args.hex} has {len(words)} words, not 1024", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        work = args.workdir.resolve() if args.workdir else Path(tmp)
        work.mkdir(parents=True, exist_ok=True)
        gold = work / "gold.v"
        subprocess.run([args.sv2v, *(str(ROOT / f) for f in RTL), "-w", str(gold)], check=True)
        gold.write_text(preload(gold.read_text(), args.hex.resolve()))
        liberty = args.liberty.resolve() if args.liberty else None
        netlist = args.netlist.resolve()
        flipped = work / "flipped.v"
        flipped.write_text(flip_one_bit(netlist.read_text()))
        open_bits, log = prove(args.yosys, work, "proof", script(gold, netlist, liberty))
        bad_bits, bad_log = prove(args.yosys, work, "control", script(gold, flipped, liberty))
    cells = "library cells" if liberty else "generic gates"
    if open_bits is None or open_bits - UNREAD:
        print(log[-3000:])
        print(f"FAIL: the boot_rom netlist ({cells}) does not equal the image")
        return 1
    if not any(bit.startswith("\\s_rdata") for bit in bad_bits or ()):
        print(bad_log[-3000:])
        print("FAIL: the control with one changed bit left no s_rdata bit unproven")
        return 1
    print(f"PASS: boot_rom netlist ({cells}) equals {args.hex.name} on all 1024 words")
    print("PASS: control, one changed bit: the proof fails")
    print(log[log.rindex("Of those cells") :].splitlines()[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
