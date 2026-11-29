#!/usr/bin/env python3
"""Mutation campaign for the sram_obs unit suite (tb/cocotb/soc/test_sram_obs.py).

Each mutant is a textual edit of rtl/soc/dft/sram_obs.sv written to OUT_DIR and fed to the very same suite through
`make SRAM_OBS_RTL=<mutant> sram_obs_sim`. A mutant is KILLED when the run fails (Verilator build or elaboration
error, or any cocotb test FAIL) and SURVIVED when all tests pass. A mutant that did not apply (pattern not found
exactly once) is an error, not a survivor.

Usage (inside the nix sim devshell):
    python3 tools/verif/mutate_sram_obs.py [--out DIR] [--build-root DIR] [--only NAME[,NAME...]]
"""

import argparse
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "rtl/soc/dft/sram_obs.sv"

TAP = "if (idx < N && (a == j || b == j)) m[idx] = 1'b1;"
FLOP = "always_ff @(posedge clk_i) obs_q[j] <= ^(obs_i & MASK);"
# (name, what it breaks, [(old, new), ...]) -- every old must occur exactly once.
MUTANTS = [
    ("dup_pair_bits_0_1", "bits 0 and 1 share the pair (0,1): a double error on them cancels",
     [(TAP, "if (idx < N && (idx == 1 ? (j == 0 || j == 1) : (a == j || b == j))) m[idx] = 1'b1;")]),
    ("dup_pair_bits_2_3", "bits 2 and 3 share one pair (a second pair-sharing site)",
     [(TAP, "if (idx < N && (idx == 3 ? (j == 0 || j == 3) : (a == j || b == j))) m[idx] = 1'b1;")]),
    ("dropped_tap_bit0_flop_b", "bit 0 taps only one flop: a single error is seen by one flop, not two",
     [(TAP, "if (idx < N && (a == j || (b == j && idx != 0))) m[idx] = 1'b1;")]),
    ("dropped_bit_5", "bit 5 is not tapped at all: an error on that net is invisible",
     [(TAP, "if (idx < N && idx != 5 && (a == j || b == j)) m[idx] = 1'b1;")]),
    ("dropped_last_bit", "the last bit is not tapped",
     [(TAP, "if (idx < N - 1 && (a == j || b == j)) m[idx] = 1'b1;")]),
    ("or_instead_of_xor", "flop holds the OR of its bits: two errors can mask each other",
     [(FLOP, "always_ff @(posedge clk_i) obs_q[j] <= |(obs_i & MASK);")]),
    ("accumulating_flop", "flop toggles instead of sampling",
     [(FLOP, "always_ff @(posedge clk_i) obs_q[j] <= obs_q[j] ^ (^(obs_i & MASK));")]),
    ("last_flop_missing", "flop K-1 has no driver",
     [("for (genvar j = 0; j < K; j++) begin : g_flop", "for (genvar j = 0; j < K - 1; j++) begin : g_flop")]),
    ("guard_removed", "the elaboration guard accepts an unsupported N, K pair",
     [("if (K < 2 || (K * (K - 1)) / 2 < N) begin : g_pairs_check", "if (K < 2) begin : g_pairs_check")]),
]


def build(name, edits, out):
    s = SRC.read_text()
    for old, new in edits:
        n = s.count(old)
        if n != 1:
            raise SystemExit(f"mutant {name}: pattern occurs {n}x (need 1): {old[:60]!r}")
        s = s.replace(old, new)
    d = out / name
    d.mkdir(parents=True, exist_ok=True)
    p = d / "sram_obs.sv"  # same basename as the original (lint DECLFILENAME)
    p.write_text(s)
    return p


def run(mut_path, build_root, target):
    cmd = ["make", "-C", str(ROOT / "tb/cocotb/soc"), target,
           f"SRAM_OBS_RTL={mut_path}", f"SIM_BUILD_ROOT={build_root}", "SIM_BUILD_MIN_FREE_MB=500"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    log = r.stdout + r.stderr
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", log)
    failing = sorted(set(re.findall(r"FAIL (test_\S+?):", log)))
    return r.returncode, m.groups() if m else None, failing, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/mut_sram_obs")
    ap.add_argument("--build-root", default="/tmp/sram_obs_mut_build")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    only = set(filter(None, a.only.split(",")))
    survivors = []
    for name, why, edits in MUTANTS:
        if only and name not in only:
            continue
        path = build(name, edits, out)
        # The guard mutant is checked by the elaboration negative control, the others by the simulation.
        target = "sram_obs_guard_neg" if name == "guard_removed" else "sram_obs_sim"
        rc, counts, failing, log = run(path, a.build_root, target)
        (out / name / "run.log").write_text(log)
        if rc == 0 and (target == "sram_obs_guard_neg" or (counts and counts[2] == "0")):
            verdict = "SURVIVED"
            survivors.append(name)
        elif counts is None:
            verdict = "KILLED (compile/lint/elaboration failure)"
        else:
            verdict = f"KILLED ({counts[2]}/{counts[0]} tests fail)"
        print(f"{name:26s} {verdict:44s} {why}", flush=True)
        if failing:
            print(f"    failing: {', '.join(failing[:6])}", flush=True)
    print("SURVIVORS:", survivors if survivors else "none")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
