#!/usr/bin/env python3
"""Generate the SVG figures of the root README in a light and a dark variant.

The APB slots come from the RTL package. The status data is in the constants below.
Edit it here, never in the SVG files.

    python tools/docs/gen_readme_figures.py           # write docs/assets/*.svg
    python tools/docs/gen_readme_figures.py --check   # fail when a file is not in sync
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path("docs/assets")
PERIPH_PKG = Path("rtl/soc/soc_periph_map_pkg.sv")

THEMES = {
    "light": {
        "bg": "#ffffff",
        "card": "#f6f6f6",
        "ink": "#191919",
        "mute": "#5c5c5c",
        "line": "#d9d9d9",
        "blue": "#257de0",
        "orange": "#f47230",
        "aqua": "#00b894",
        "neg": "#ec4647",
    },
    "dark": {
        "bg": "#191919",
        "card": "#242424",
        "ink": "#efefef",
        "mute": "#a8a8a8",
        "line": "#444444",
        "blue": "#338ced",
        "orange": "#e76624",
        "aqua": "#00a888",
        "neg": "#eb6263",
    },
}

SNAPSHOT = dt.date(2026, 12, 22)

TILES = [
    ("Planned phases complete", "8 of 8", "Phase 0 to Phase 7"),
    ("SoC regression floor in CI", "1,087", "cocotb tests that must pass"),
    ("Traced requirements", "157", "each has a check, a test or a review"),
    ("Sky130 LVS / routing DRC", "0 / 0", "errors, latest SoC harden"),
]

# Name, completion date.
PHASES = [
    ("Phase 0  Specs and reference models", dt.date(2026, 1, 18)),
    ("Phase 1  Single-cycle RV32I CPU", dt.date(2026, 2, 13)),
    ("Phase 2  Pipelined CPU, interrupts", dt.date(2026, 3, 8)),
    ("Phase 3  L1 caches", dt.date(2026, 5, 21)),
    ("Phase 4  GPU-lite SIMT engine", dt.date(2026, 5, 27)),
    ("Phase 7  Mixed-signal PLL", dt.date(2026, 6, 20)),
    ("Phase 5  SoC integration", dt.date(2026, 6, 24)),
    ("Phase 6  Peripherals, crypto, NPU", dt.date(2026, 10, 5)),
]
# Name, date on which the track opened.
TRACKS = [
    ("DFT  Scan, MBIST, JTAG", dt.date(2026, 10, 10)),
    ("FPGA  Nexys Video prototype", dt.date(2026, 10, 10)),
]

# Run date, what changed, worst core_clk setup slack at max_ss in ns.
SLACK = [
    ("Oct 25", "Before scan", 0.134),
    ("Oct 26", "Scan inserted", 0.002),
    ("Oct 27", "Crypto scan gate", -0.153),
    ("Oct 28", "Wire-length limit", -0.055),
    ("Nov 28", "Newer RTL, scan fix", -0.376),
]


class Svg:
    """Collect SVG elements that use the colours of one theme."""

    def __init__(self, width: int, height: int, theme: str, title: str, desc: str) -> None:
        self.c = THEMES[theme]
        self.width = width
        self.height = height
        self.items = [
            f"<title>{escape(title)}</title>",
            f"<desc>{escape(desc)}</desc>",
            f'<rect width="{width}" height="{height}" rx="12" fill="{self.c["bg"]}"/>',
        ]

    def text(
        self,
        x: float,
        y: float,
        value: str,
        size: int = 14,
        ink: str = "ink",
        anchor: str = "start",
        bold: bool = False,
    ) -> None:
        """Add one line of text."""
        weight = ' font-weight="600"' if bold else ""
        self.items.append(
            f'<text x="{x:g}" y="{y:g}" font-size="{size}" fill="{self.c[ink]}" '
            f'text-anchor="{anchor}"{weight}>'
            f"{escape(value)}</text>"
        )

    def box(
        self, x: float, y: float, w: float, h: float, stroke: str = "line", fill: str = "card"
    ) -> None:
        """Add a card with a neutral fill and a coloured outline."""
        self.items.append(
            f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="8" fill="{self.c[fill]}" '
            f'stroke="{self.c[stroke]}" stroke-width="1.5"/>'
        )

    def zone(self, x: float, y: float, w: float, h: float, hue: str) -> None:
        """Add a domain area: a light wash with an outline of the same hue."""
        self.items.append(
            f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="12" '
            f'fill="{self.c[hue]}" fill-opacity="0.10" stroke="{self.c[hue]}" stroke-width="1.5"/>'
        )

    def label_box(
        self, x: float, y: float, w: float, h: float, head: str, sub: str = "", stroke: str = "line"
    ) -> None:
        """Add a card with a centred heading and an optional second line."""
        self.box(x, y, w, h, stroke)
        mid = x + w / 2
        if sub:
            self.text(mid, y + h / 2 - 3, head, 14, anchor="middle", bold=True)
            self.text(mid, y + h / 2 + 15, sub, 12, "mute", "middle")
        else:
            self.text(mid, y + h / 2 + 5, head, 14, anchor="middle", bold=True)

    def line(
        self, x1: float, y1: float, x2: float, y2: float, ink: str = "line", width: float = 1
    ) -> None:
        """Add a straight line."""
        self.items.append(
            f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" '
            f'stroke="{self.c[ink]}" stroke-width="{width:g}"/>'
        )

    def arrow(self, x: float, y1: float, y2: float) -> None:
        """Add a vertical arrow that points down from y1 to y2."""
        self.line(x, y1, x, y2 - 6, "mute", 1.5)
        self.items.append(f'<path d="M{x - 5:g} {y2 - 8:g}h10l-5 8z" fill="{self.c["mute"]}"/>')

    def render(self) -> str:
        """Return the document."""
        body = "\n".join(self.items)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
            'role="img" '
            'font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif">\n'
            f"{body}\n</svg>\n"
        )


def apb_slots(root: Path) -> list[tuple[str, str]]:
    """Return the name and the base address of each APB slot, in index order."""
    text = (root / PERIPH_PKG).read_text(encoding="utf-8")
    index = {
        name: int(num)
        for name, num in re.findall(r"localparam int unsigned APB_(\w+)\s*=\s*(\d+);", text)
        if name != "N_SLAVES"
    }
    base = dict(
        re.findall(r"localparam logic \[31:0\] APB_(\w+)_BASE\s*=\s*32'h([0-9A-Fa-f_]+);", text)
    )
    count = re.search(r"APB_N_SLAVES\s*=\s*(\d+);", text)
    if count is None or sorted(index.values()) != list(range(int(count.group(1)))):
        raise ValueError(f"{PERIPH_PKG}: the APB slot constants are not a complete list")
    return [(name, "0x" + base[name].upper()) for name in sorted(index, key=lambda key: index[key])]


def architecture(theme: str, root: Path) -> str:
    """Draw the block diagram of the SoC."""
    slots = apb_slots(root)
    svg = Svg(
        1200,
        850,
        theme,
        "SoC architecture",
        "CPU, GPU and DMA are masters of an AXI4 crossbar. "
        "The crossbar leads to the boot ROM, the SRAM and a bridge to "
        f"{len(slots)} APB slots. A JTAG TAP controls scan and memory self-test.",
    )
    svg.text(30, 40, "RV32I + GPU-lite SoC", 22, bold=True)
    for x, hue, name in (
        (560, "blue", "CPU domain"),
        (710, "orange", "GPU domain"),
        (860, "aqua", "Core domain, always on"),
    ):
        svg.items.append(f'<circle cx="{x}" cy="35" r="6" fill="{svg.c[hue]}"/>')
        svg.text(x + 14, 40, name, 14, "mute")

    svg.zone(30, 65, 520, 190, "blue")
    svg.text(48, 92, "RV32I + Zicsr CPU", 16, bold=True)
    svg.text(532, 92, "5-stage, in order", 13, "mute", "end")
    for i, stage in enumerate(("IF", "ID", "EX", "MEM", "WB")):
        svg.label_box(48 + i * 98, 108, 92, 40, stage)
    svg.label_box(48, 162, 239, 48, "I-cache", "4 KB, direct-mapped, FENCE.I")
    svg.label_box(293, 162, 239, 48, "D-cache", "4 KB, direct-mapped, write-back")
    svg.text(290, 240, "EX has four sub-stages: EX1a, EX1c, EX1b, EX2", 12, "mute", "middle")

    svg.zone(570, 65, 360, 190, "orange")
    svg.text(588, 92, "GPU-lite SIMT engine", 16, bold=True)
    svg.text(912, 92, "1 compute unit", 13, "mute", "end")
    svg.label_box(588, 108, 158, 48, "Warp scheduler", "up to 8 warps")
    svg.label_box(754, 108, 158, 48, "Vector ALU", "8 lanes")
    svg.label_box(588, 166, 158, 48, "Shared memory", "16 KB")
    svg.label_box(754, 166, 158, 48, "Memory unit", "AXI4 data master")
    svg.text(750, 240, "Two masters: instruction fetch and data", 12, "mute", "middle")

    svg.zone(950, 65, 220, 190, "aqua")
    svg.label_box(968, 108, 184, 106, "DMA engine", "AXI4 bursts")

    svg.arrow(290, 255, 285)
    svg.label_box(170, 285, 240, 44, "Async AXI FIFO", "clock-domain crossing", "blue")
    svg.arrow(290, 329, 360)
    svg.arrow(690, 255, 360)
    svg.arrow(810, 255, 360)
    svg.arrow(1060, 255, 360)

    svg.zone(30, 360, 1140, 54, "aqua")
    svg.text(
        600,
        393,
        "AXI4 crossbar: 4 masters, 3 slaves, round-robin arbitration",
        16,
        anchor="middle",
        bold=True,
    )

    for x, head, sub in (
        (30, "Boot ROM", "0x0000_1000"),
        (418, "SRAM controller", "0x0000_2000"),
        (806, "AXI4-Lite and APB bridge", "0x2000_0000 window"),
    ):
        svg.arrow(x + 182, 414, 442)
        svg.label_box(x, 442, 364, 54, head, sub, "aqua")
    svg.arrow(988, 496, 526)

    svg.zone(30, 526, 1140, 194, "aqua")
    svg.text(48, 552, f"{len(slots)} APB slots", 16, bold=True)
    svg.text(
        1152,
        552,
        "GPU control 0x2000_1000 and DMA control 0x2000_5000 are on the AXI4-Lite interconnect",
        12,
        "mute",
        "end",
    )
    cols = -(-len(slots) // 2)
    step = 1110 / cols
    for i, (name, base) in enumerate(slots):
        svg.label_box(48 + (i % cols) * step, 566 + (i // cols) * 74, step - 10, 64, name, base)

    svg.box(30, 742, 1140, 78, "mute", "bg")
    svg.text(48, 768, "Design for test", 16, bold=True)
    svg.text(48, 792, "IEEE 1149.1 JTAG TAP", 13, "mute")
    svg.label_box(290, 756, 280, 50, "8 scan chains", "6 in the fabric, 2 in the CPU macro")
    svg.label_box(582, 756, 280, 50, "Memory self-test", "collars on 12 SRAM macros")
    svg.label_box(874, 756, 280, 50, "Observe flops", "on the 2 SoC SRAM macros")
    return svg.render()


def status(theme: str) -> str:
    """Draw the status tiles and the phase timeline."""
    svg = Svg(
        1200,
        610,
        theme,
        "Project status",
        "Phases 0 to 7 are complete. The DFT and FPGA tracks are in progress. Snapshot of "
        + SNAPSHOT.isoformat()
        + ".",
    )
    for i, (label, value, note) in enumerate(TILES):
        x = 30 + i * 288
        svg.box(x, 30, 276, 116)
        svg.text(x + 18, 58, label, 14, "mute")
        svg.text(x + 18, 100, value, 34, bold=True)
        svg.text(x + 18, 128, note, 13, "mute")

    left, right, top, row = 330, 1140, 200, 34
    first = dt.date(2026, 1, 1)
    scale = (right - left) / (dt.date(2027, 1, 1) - first).days

    def pos(day: dt.date) -> float:
        return left + (day - first).days * scale

    bottom = top + row * (len(PHASES) + len(TRACKS)) + 6
    for month in range(1, 13):
        tick = pos(dt.date(2026, month, 1))
        svg.line(tick, top, tick, bottom)
        svg.text(tick + 4, top - 8, dt.date(2026, month, 1).strftime("%b"), 12, "mute")
    svg.text(30, top - 8, "Milestones, 2026", 16, bold=True)
    for i, (name, day) in enumerate(PHASES):
        y = top + row * i + 20
        dot = pos(day)
        svg.text(30, y + 5, name)
        svg.line(left, y, right, y)
        svg.items.append(
            f'<circle cx="{dot:.1f}" cy="{y}" r="6" fill="{svg.c["blue"]}" '
            f'stroke="{svg.c["bg"]}" stroke-width="2"/>'
        )
        svg.text(dot + 12, y - 3, f"Done {day.strftime('%b')} {day.day}", 12, "mute")
    for i, (name, day) in enumerate(TRACKS):
        y = top + row * (len(PHASES) + i) + 20
        svg.text(30, y + 5, name)
        svg.items.append(
            f'<rect x="{pos(day):.1f}" y="{y - 8}" width="{pos(SNAPSHOT) - pos(day):.1f}" '
            f'height="16" rx="4" fill="{svg.c["orange"]}"/>'
        )
        svg.text(pos(day) - 10, y + 5, "In progress", 13, "mute", "end")
    svg.text(
        30,
        bottom + 32,
        f"Snapshot {SNAPSHOT.isoformat()}. A dot is a completion date. "
        "A bar starts when the track opened.",
        12,
        "mute",
    )
    return svg.render()


def slack(theme: str) -> str:
    """Draw the slow-corner setup slack of selected Sky130 SoC hardens."""
    svg = Svg(
        1200,
        460,
        theme,
        "Sky130 SoC setup slack at the max_ss corner",
        "Worst setup slack in ns: "
        + ", ".join(f"{day} {value:+.3f}" for day, _, value in SLACK)
        + ".",
    )
    svg.text(30, 40, "Sky130 SoC: worst setup slack at the slowest corner (max_ss)", 18, bold=True)
    svg.text(
        30,
        64,
        "ns, core_clk at 40 MHz, selected hardens of 2026. Below zero fails timing.",
        13,
        "mute",
    )
    left, right, zero, unit = 90, 1170, 170, 480
    for tick in (0.1, 0.0, -0.1, -0.2, -0.3):
        y = zero - tick * unit
        svg.line(left, y, right, y, "mute" if tick == 0 else "line")
        svg.text(left - 12, y + 4, f"{tick:+.1f}" if tick else "0", 12, "mute", "end")
    step = (right - left) / len(SLACK)
    for i, (day, change, value) in enumerate(SLACK):
        x = left + step * (i + 0.5)
        size = abs(value) * unit
        r = min(4.0, size)
        way = -1 if value > 0 else 1
        tip = zero + way * size
        svg.items.append(
            f'<path d="M{x - 12:g} {zero}V{tip - way * r:g}'
            f"Q{x - 12:g} {tip:g} {x - 12 + r:g} {tip:g}"
            f'H{x + 12 - r:g}Q{x + 12:g} {tip:g} {x + 12:g} {tip - way * r:g}V{zero}z" '
            f'fill="{svg.c["blue" if value > 0 else "neg"]}"/>'
        )
        svg.text(
            x, tip - 9 if value > 0 else tip + 19, f"{value:+.3f}", 14, anchor="middle", bold=True
        )
        svg.text(x, 412, day, 14, anchor="middle", bold=True)
        svg.text(x, 432, change, 13, "mute", "middle")
    return svg.render()


def figures(root: Path) -> dict[Path, str]:
    """Return the text of each output file."""
    out: dict[Path, str] = {}
    for theme in THEMES:
        out[OUT_DIR / f"soc-architecture-{theme}.svg"] = architecture(theme, root)
        out[OUT_DIR / f"project-status-{theme}.svg"] = status(theme)
        out[OUT_DIR / f"sky130-setup-slack-{theme}.svg"] = slack(theme)
    return out


def main(argv: list[str] | None = None) -> int:
    """Write the figures, or compare them with the files."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--check", action="store_true", help="write nothing; exit 1 when a file is not in sync"
    )
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    stale = []
    for rel, text in figures(args.root).items():
        path = args.root / rel
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                stale.append(rel.as_posix())
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    if stale:
        print(
            "gen_readme_figures: not in sync, run python tools/docs/gen_readme_figures.py: "
            + ", ".join(stale)
        )
        return 1
    print(
        "gen_readme_figures: files are in sync"
        if args.check
        else "gen_readme_figures: files written"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
