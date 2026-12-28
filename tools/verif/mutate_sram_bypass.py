#!/usr/bin/env python3
"""Mutation campaign for the SRAM read-data bypass suites (test_sram_bypass.py for the two caches,
test_soc_sram_bypass.py for the two SoC-fabric memories, both in tb/cocotb/soc).

Each mutant is a textual edit of the bypass module or of one wrapper, written to OUT_DIR and fed to
the suite that compiles it through `make SRAM_BYPASS_*_RTL=<mutant> <target>`. A mutant of the
bypass module goes to both suites, and each of them must fail. A mutant is KILLED when the run fails
and SURVIVED when all tests pass. A pattern that does not occur exactly once is an error, not a
survivor.

Usage (inside the nix sim devshell):
    python3 tools/verif/mutate_sram_bypass.py [--out DIR] [--build-root DIR] [--only NAME[,NAME...]]
"""

import argparse
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCES = {
    "SRAM_BYPASS_RTL": ROOT / "rtl/soc/dft/sram_dout_bypass.sv",
    "SRAM_BYPASS_ICACHE_RTL": ROOT / "rtl/mem/rv32i_icache.sv",
    "SRAM_BYPASS_DCACHE_RTL": ROOT / "rtl/mem/rv32i_dcache.sv",
    "SRAM_BYPASS_CTRL_RTL": ROOT / "rtl/soc/sram_controller.sv",
    "SRAM_BYPASS_WMEM_RTL": ROOT / "rtl/npu/npu_weight_mem.sv",
}
CACHE_SIM, SOC_SIM = "sram_bypass_sim", "soc_sram_bypass_sim"
# Simulation targets that compile each source.
TARGETS = {
    "SRAM_BYPASS_RTL": (CACHE_SIM, SOC_SIM),
    "SRAM_BYPASS_ICACHE_RTL": (CACHE_SIM,),
    "SRAM_BYPASS_DCACHE_RTL": (CACHE_SIM,),
    "SRAM_BYPASS_CTRL_RTL": (SOC_SIM,),
    "SRAM_BYPASS_WMEM_RTL": (SOC_SIM,),
}
MUX = "assign dout_w = scan_mode_i ? ~hold_i : macro_dout_i;"

# (name, what it breaks, source variable, old, new) -- every old must occur exactly once.
MUTANTS = [
    (
        "no_bypass",
        "scan mode still forwards the macro",
        "SRAM_BYPASS_RTL",
        MUX,
        "assign dout_w = macro_dout_i;",
    ),
    (
        "no_inversion",
        "capture equals hold, so the capture enable is not testable",
        "SRAM_BYPASS_RTL",
        MUX,
        "assign dout_w = scan_mode_i ? hold_i : macro_dout_i;",
    ),
    (
        "select_inverted",
        "the bypass is active in functional mode",
        "SRAM_BYPASS_RTL",
        MUX,
        "assign dout_w = !scan_mode_i ? ~hold_i : macro_dout_i;",
    ),
    (
        "constant_value",
        "the bypass value is not controllable",
        "SRAM_BYPASS_RTL",
        MUX,
        "assign dout_w = scan_mode_i ? '0 : macro_dout_i;",
    ),
    (
        "one_bit_not_bypassed",
        "bit 0 still forwards the macro in scan mode",
        "SRAM_BYPASS_RTL",
        MUX,
        "assign dout_w = scan_mode_i ? {~hold_i[W-1:1], macro_dout_i[0]} : macro_dout_i;",
    ),
    (
        "sram_p0_scan_tied_off",
        "the port-0 bypass of sram_controller never switches",
        "SRAM_BYPASS_CTRL_RTL",
        ".scan_mode_i  (scan_mode_i),\n        .macro_dout_i (macro_dout0_w),",
        ".scan_mode_i  (1'b0),\n        .macro_dout_i (macro_dout0_w),",
    ),
    (
        "sram_p1_scan_tied_off",
        "the port-1 bypass of sram_controller never switches",
        "SRAM_BYPASS_CTRL_RTL",
        ".scan_mode_i  (scan_mode_i),\n        .macro_dout_i (macro_dout1_w),",
        ".scan_mode_i  (1'b0),\n        .macro_dout_i (macro_dout1_w),",
    ),
    (
        "sram_p0_collar_raw",
        "the port-0 collar register reads the macro directly",
        "SRAM_BYPASS_CTRL_RTL",
        ".dout_i    (mem_dout0_unused),",
        ".dout_i    (macro_dout0_w),",
    ),
    (
        "sram_p1_collar_raw",
        "the port-1 collar register reads the macro directly",
        "SRAM_BYPASS_CTRL_RTL",
        ".dout_i    (mem_dout1),",
        ".dout_i    (macro_dout1_w),",
    ),
    (
        "sram_p1_hold_word0",
        "port 1 holds from skid-buffer word 0",
        "SRAM_BYPASS_CTRL_RTL",
        ".hold_i       (buf_data_q[1]),",
        ".hold_i       (buf_data_q[0]),",
    ),
    (
        "wmem_scan_tied_off",
        "the weight-memory bypass never switches",
        "SRAM_BYPASS_WMEM_RTL",
        ".scan_mode_i  (scan_mode_i),",
        ".scan_mode_i  (1'b0),",
    ),
    (
        "wmem_capture_raw",
        "the weight-memory capture register loads the macro directly",
        "SRAM_BYPASS_WMEM_RTL",
        "rd_data_o <= mux_dout_w;",
        "rd_data_o <= macro_dout_w;",
    ),
    (
        "wmem_collar_raw",
        "the weight-memory collar register reads the macro directly",
        "SRAM_BYPASS_WMEM_RTL",
        ".dout_i    (mux_dout_w),",
        ".dout_i    (macro_dout_w),",
    ),
    (
        "wmem_hold_collar",
        "the weight-memory bypass holds from the gated collar register",
        "SRAM_BYPASS_WMEM_RTL",
        ".hold_i       (rd_data_o),",
        ".hold_i       (mb_dout0_o),",
    ),
    (
        "ic_tag_collar_raw",
        "I$ tag compare reads the macro directly",
        "SRAM_BYPASS_ICACHE_RTL",
        ".dout0_i    (tag_rdata),",
        ".dout0_i    (tag_dout0),",
    ),
    (
        "dc_data_collar_raw",
        "D$ data compares read the macros directly",
        "SRAM_BYPASS_DCACHE_RTL",
        ".dout0_i    (data_rdata[gw]),",
        ".dout0_i    (data_dout0[gw]),",
    ),
    (
        "ic_tag_capture_raw",
        "I$ tag register loads the macro directly",
        "SRAM_BYPASS_ICACHE_RTL",
        "tag_dout_r <= tag_rdata;",
        "tag_dout_r <= tag_dout0;",
    ),
    (
        "dc_data_capture_raw",
        "D$ data registers load the macros directly",
        "SRAM_BYPASS_DCACHE_RTL",
        "data_dout_r[i] <= data_rdata[i];",
        "data_dout_r[i] <= data_dout0[i];",
    ),
    (
        "dc_hold_wrong_bank",
        "all D$ banks take the value of bank 0",
        "SRAM_BYPASS_DCACHE_RTL",
        ".hold_i       (data_dout_r[gw]),",
        ".hold_i       (data_dout_r[0]),",
    ),
    (
        "ic_tag_hold_one_source",
        "I$ tag bypass no longer borrows the upper bits from bank 0",
        "SRAM_BYPASS_ICACHE_RTL",
        ".hold_i       ({data_dout_r[0][31:TAG_BITS], tag_dout_r[TAG_BITS-1:0]}),",
        ".hold_i       (tag_dout_r),",
    ),
    (
        "dc_tag_scan_tied_off",
        "the D$ tag bypass never switches",
        "SRAM_BYPASS_DCACHE_RTL",
        ".scan_mode_i  (scan_mode_i),\n        .macro_dout_i (tag_dout0),",
        ".scan_mode_i  (1'b0),\n        .macro_dout_i (tag_dout0),",
    ),
    (
        "dc_tag_collar_raw",
        "D$ tag compare reads the macro directly",
        "SRAM_BYPASS_DCACHE_RTL",
        ".dout0_i    (tag_rdata),",
        ".dout0_i    (tag_dout0),",
    ),
    (
        "ic_data_collar_raw",
        "I$ data compares read the macros directly",
        "SRAM_BYPASS_ICACHE_RTL",
        ".dout0_i    (data_rdata[gw]),",
        ".dout0_i    (data_dout0[gw]),",
    ),
    (
        "dc_tag_capture_raw",
        "D$ tag register loads the macro directly",
        "SRAM_BYPASS_DCACHE_RTL",
        "tag_dout_r <= tag_rdata;",
        "tag_dout_r <= tag_dout0;",
    ),
    (
        "ic_data_capture_raw",
        "I$ data registers load the macros directly",
        "SRAM_BYPASS_ICACHE_RTL",
        "data_dout_r[i] <= data_rdata[i];",
        "data_dout_r[i] <= data_dout0[i];",
    ),
    (
        "ic_data_hold_wrong_bank",
        "all I$ banks take the value of bank 0",
        "SRAM_BYPASS_ICACHE_RTL",
        ".hold_i       (data_dout_r[gw]),",
        ".hold_i       (data_dout_r[0]),",
    ),
    (
        "dc_tag_hold_wrong_bank",
        "D$ tag upper bits come from bank 1",
        "SRAM_BYPASS_DCACHE_RTL",
        "data_dout_r[0][31:TAG_BITS], tag_dout_r",
        "data_dout_r[1][31:TAG_BITS], tag_dout_r",
    ),
    (
        "ic_data_scan_tied_off",
        "the I$ data bypasses never switch",
        "SRAM_BYPASS_ICACHE_RTL",
        ".scan_mode_i  (scan_mode_i),\n                .macro_dout_i (data_dout0[gw]),",
        ".scan_mode_i  (1'b0),\n                .macro_dout_i (data_dout0[gw]),",
    ),
    (
        "dc_stale_valid_after_reset",
        "D$ reset keeps the valid bits of the scan test",
        "SRAM_BYPASS_DCACHE_RTL",
        "valid_array[j] <= 1'b0;\n                dirty_array[j] <= 1'b0;",
        "dirty_array[j] <= 1'b0;",
    ),
]


def build(name: str, var: str, old: str, new: str, out: pathlib.Path) -> pathlib.Path:
    """Build."""
    src = SOURCES[var]
    text = src.read_text()
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"mutant {name}: pattern occurs {count}x (need 1): {old[:60]!r}")
    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / src.name  # same basename as the original (lint DECLFILENAME)
    path.write_text(text.replace(old, new))
    return path


def simulate(
    target: str, var: str, path: pathlib.Path, build_root: str, log_file: pathlib.Path
) -> str:
    """Run one suite on one mutant and return the verdict."""
    cmd = [
        "make",
        "-C",
        str(ROOT / "tb/cocotb/soc"),
        target,
        f"{var}={path}",
        f"SIM_BUILD_ROOT={build_root}",
        "SIM_BUILD_MIN_FREE_MB=500",
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    log = r.stdout + r.stderr
    log_file.write_text(log)
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", log)
    if r.returncode == 0 and m and m.group(3) == "0":
        return "SURVIVED"
    if m is None:
        # A build failure says nothing about the tests, so it does not count as a kill.
        return "ERROR (no test result)"
    return f"KILLED ({m.group(3)}/{m.group(1)} tests fail)"


def main() -> int:
    """Run the mutants and return 1 if one survives."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/mut_sram_bypass")
    ap.add_argument("--build-root", default="/tmp/sram_bypass_mut_build")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    only = set(filter(None, a.only.split(",")))
    survivors = []
    for name, why, var, old, new in MUTANTS:
        if only and name not in only:
            continue
        path = build(name, var, old, new, out)
        for target in TARGETS[var]:
            verdict = simulate(target, var, path, a.build_root, out / name / f"{target}.log")
            if not verdict.startswith("KILLED"):
                survivors.append(f"{name}:{target}")
            print(f"{name:24s} {target:20s} {verdict:28s} {why}", flush=True)
    print("SURVIVORS:", survivors if survivors else "none")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
