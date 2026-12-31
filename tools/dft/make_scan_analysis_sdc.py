#!/usr/bin/env python3
"""Analysis-only SDC for timing the scan_out_o gate path (bead j41m.17). NOT a sign-off constraint.

usage: make_scan_analysis_sdc.py [--scan-mode] OUT.sdc [REPO_SDC]

--scan-mode writes the pin-scan view instead: scan_mode_i = 1, tck_i = 0, trst_ni = 0, a clock on
scan_clk_i, and no asynchronous clock groups (one tester clock drives all). Read it with
CVT_SDC_SCAN_VIEW=1. The view ends with the text of
pnr/sky130/soc/constraints/sky130_soc_scan_view.sdc: scan_en_i is timed, the static scan-enable
sources and the TDO outputs have exceptions.

The repo SDC (pnr/sky130/soc/constraints/sky130_soc.sdc) takes scan_out_o out of timing with
``set_false_path -to [get_ports scan_out_o]`` (functional-mode constraint), so the flow STA never times the new
crypto_wipe_done -> AND2 -> scan_out_o path. This writes a COPY with that one line removed and a 0 ns output delay on
core_clk appended (the full 25 ns period). The repo SDC is not modified. Use it as STA_SDC for
pnr/scripts/sta_load_sky130_soc.tcl together with pnr/scripts/sta_scan_gate_paths_sky130_soc.tcl (STA_CMDS).
"""
import sys
from pathlib import Path

SCAN_VIEW_SDC = (
    Path(__file__).resolve().parents[2] / "pnr/sky130/soc/constraints/sky130_soc_scan_view.sdc"
)

FALSE_PATH = "if {[llength [get_ports -quiet scan_out_o]] > 0} { set_false_path -to [get_ports scan_out_o] }"


CASE = "{scan_mode_i 0 scan_en_i 0 scan_rst_ni 1}"
FROM = "{scan_mode_i scan_en_i scan_rst_ni scan_clk_i scan_in_i}"
GROUPS = "set_clock_groups -name async_domains -asynchronous {*}$_async_groups"


def make_scan_mode(src_text: str) -> str:
    """Return the pin-scan view of the repo SDC. Each replaced line must occur exactly once."""
    out = src_text
    for old, new in (
        (CASE, "{scan_mode_i 1 scan_rst_ni 1 tck_i 0 trst_ni 0}"),
        (FROM, "{scan_mode_i scan_rst_ni scan_in_i}"),
        (GROUPS, "# ANALYSIS-ONLY: clock groups removed, one tester clock"),
    ):
        if out.count(old) != 1:
            raise SystemExit(f"repo SDC: expected exactly one '{old}'; update this script")
        out = out.replace(old, new)
    return out + (
        "\n# ANALYSIS-ONLY: the test clock of pin scan\n"
        "create_clock -name scan_clk -period $clock_period [get_ports scan_clk_i]\n"
        "set_clock_uncertainty -setup 0.300 [get_clocks scan_clk]\n"
        "set_clock_uncertainty -hold  0.150 [get_clocks scan_clk]\n\n"
    ) + SCAN_VIEW_SDC.read_text(encoding="utf-8")


def make(src_text: str) -> str:
    if src_text.count(FALSE_PATH) != 1:
        raise SystemExit("repo SDC: expected exactly one scan_out_o false-path line; it changed, update this script")
    out = src_text.replace(FALSE_PATH, "# ANALYSIS-ONLY: scan_out_o false path removed (see the constraint appended at the end)")
    out += (
        "\n# ANALYSIS-ONLY (bead j41m.17, user-approved, NOT the repo SDC): scan_out_o sampled on core_clk, 0 ns output delay\n"
        "set_output_delay 0 -clock [get_clocks core_clk] [get_ports scan_out_o]\n"
    )
    return out


def main() -> int:
    argv = [a for a in sys.argv[1:] if a != "--scan-mode"]
    scan_mode = len(argv) != len(sys.argv[1:])
    if not argv:
        print(__doc__)
        return 2
    default = Path(__file__).resolve().parents[2] / "pnr/sky130/soc/constraints/sky130_soc.sdc"
    src = Path(argv[1]) if len(argv) > 1 else default
    builder = make_scan_mode if scan_mode else make
    Path(argv[0]).write_text(builder(src.read_text()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
