#!/usr/bin/env python3
"""Make rtl/soc/boot_rom_image.sv, the constants of the boot ROM, from the approved image.

The input is sw/bootrom/prebuilt/boot_rom.hex: 1024 lines, line i is the word at 0x1000 + 4 * i.
The generator stops when the file is missing, has another length, has a bad line or does not have
the approved SHA-256. It never fills a word with a default. To approve a new image, change
APPROVED_SHA256 and run the generator again.

The output is an AND-OR of two one-hot address decodes, so it has no memory and no shifter cell.

  (no option)  write the module
  --check      the committed module equals a fresh one; write nothing

Exit 0 = pass, 1 = bad image or stale module, 2 = a file is missing.

Doc: ds:ch:mod-boot
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEX = ROOT / "sw/bootrom/prebuilt/boot_rom.hex"
OUT = ROOT / "rtl/soc/boot_rom_image.sv"
# The owner approves the contents of the boot ROM. This is the hash of the approved hex file.
APPROVED_SHA256 = "822b449773a0d83dc6099b457f420d431c2b786c27f1afb031ee0895bbc1c680"
ROM_WORDS = 1024
COLS = 32  # words per row: idx_i[4:0] selects the column, idx_i[9:5] the row
WORD = re.compile(r"[0-9a-f]{8}")


def load_image(path: Path, approved: str = APPROVED_SHA256) -> list[int]:
    """Return the ROM words of `path`, or raise ValueError with the reason to refuse it."""
    data = path.read_bytes()
    lines = data.decode("ascii", errors="replace").split("\n")
    if lines and not lines[-1]:
        lines.pop()
    if len(lines) != ROM_WORDS:
        kind = "short" if len(lines) < ROM_WORDS else "long"
        raise ValueError(f"{path.name} is {kind}: {len(lines)} lines, the ROM has {ROM_WORDS}")
    for num, line in enumerate(lines, 1):
        if not WORD.fullmatch(line):
            raise ValueError(f"{path.name} line {num} is not 8 lowercase hex digits: {line!r}")
    digest = hashlib.sha256(data).hexdigest()
    if digest != approved:
        raise ValueError(f"{path.name} is not the approved image: sha256 {digest}, not {approved}")
    return [int(line, 16) for line in lines]


def render(words: list[int], digest: str = APPROVED_SHA256) -> str:
    """Return the SystemVerilog text of module boot_rom_image for `words`."""
    out = [
        "// GENERATED FILE. Do not edit. Run: python3 tools/fw/gen_boot_rom_sv.py",
        "// Source: sw/bootrom/prebuilt/boot_rom.hex",
        f"// sha256: {digest}",
        "//",
        "// Constants of the 1024-word boot ROM: data_o is word idx_i of the image. No state.",
        "// Only a build that defines BOOT_ROM_IMAGE contains the module.",
        "// Doc: ds:ch:mod-boot",
        "",
        "`ifdef BOOT_ROM_IMAGE",
        "module boot_rom_image (",
        "    input  logic [9:0]  idx_i,",
        "    output logic [31:0] data_o",
        ");",
        "",
        "    // One-hot decodes. A column or a row that holds only zero words has no reader.",
        "    /* verilator lint_off UNUSEDSIGNAL */",
        "    logic [31:0] col;",
        "    logic [31:0] row;",
        "    /* verilator lint_on  UNUSEDSIGNAL */",
        "",
        "    for (genvar i = 0; i < 32; i++) begin : g_dec",
        "        assign col[i] = (idx_i[4:0] == 5'(i));",
        "        assign row[i] = (idx_i[9:5] == 5'(i));",
        "    end",
    ]
    used = []
    for num in range(ROM_WORDS // COLS):
        terms = [
            f"({{32{{col[{col}]}}}} & 32'h{word:08x})"
            for col, word in enumerate(words[num * COLS : (num + 1) * COLS])
            if word
        ]
        if not terms:
            continue
        used.append(f"row_data_{num}")
        out += [
            "",
            f"    logic [31:0] row_data_{num};",
            f"    assign row_data_{num} = {{32{{row[{num}]}}}} & (",
            "        " + "\n      | ".join(terms),
            "    );",
        ]
    joined = "\n      | ".join(used) if used else "32'h00000000"
    out += [
        "",
        "    assign data_o =",
        f"        {joined};",
        "",
        "endmodule : boot_rom_image",
        "`endif",
        "",
    ]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    """Write or check the module; return the exit code."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="compare, write nothing")
    ap.add_argument("--hex", type=Path, default=HEX)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if not args.hex.is_file():
        print(f"ERROR: the boot ROM image {args.hex} is missing", file=sys.stderr)
        return 2
    try:
        text = render(load_image(args.hex))
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if not args.check:
        args.out.write_text(text)
        print(f"wrote {args.out}")
        return 0
    if not args.out.is_file():
        print(f"ERROR: {args.out} is missing", file=sys.stderr)
        return 2
    if args.out.read_text() != text:
        print(f"ERROR: {args.out} is stale: run {Path(__file__).name}", file=sys.stderr)
        return 1
    print(f"boot ROM constants OK, image sha256 {APPROVED_SHA256}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
