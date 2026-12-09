#!/usr/bin/env python3
"""Run every self-checking case (files with a '// SIMCASE' header, excluding repro dirs) on an OLD and a
NEW xezim binary and report cases whose verdict or printed output differs. xezim only. Python 3.6.
  retest_cases.py --old OLD --new NEW [--out DIR]"""
import argparse, glob, json, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
def run(case, xbin, out):
    env = dict(os.environ); env["XEZIM_BIN"] = xbin
    subprocess.run([sys.executable, os.path.join(HERE, "run_case.py"), case, "--sim", "xezim", "--out", out,
                    "--json", os.path.join(out, "rows.jsonl")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, timeout=600)
    stem = os.path.splitext(os.path.basename(case))[0]
    rows = [json.loads(l) for l in open(os.path.join(out, "rows.jsonl")) if l.strip()] if os.path.exists(os.path.join(out, "rows.jsonl")) else []
    row = [r for r in rows if r["case"] == stem][-1:] or [{"verdict": "NOROW"}]
    log = os.path.join(out, stem, "xezim", "combined.log")
    text = open(log, errors="replace").read() if os.path.exists(log) else ""
    keep = [l for l in text.splitlines() if not re.match(r"(===|git |tag |Simulation finished|xezim version|\[xezim\]\[hang)", l)]
    return row[0]["verdict"], keep
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--old", required=True); ap.add_argument("--new", required=True)
    ap.add_argument("--out", default="/nobackup/cng11/xezim_eval/retest_675befe7/cases")
    a = ap.parse_args()
    cases = []
    for f in sorted(glob.glob(os.path.join(HERE, "cases", "**", "*.sv"), recursive=True)):
        if "/repro" in f or "/harness/" in f or "/cli/" in f or "/upf/" in f or "/cocotb/" in f: continue
        head = open(f, errors="replace").read(2000)
        if "SIMCASE" in head: cases.append(f)
    print("%d cases" % len(cases)); same = 0; diffs = []
    for c in cases:
        vo, lo = run(c, a.old, os.path.join(a.out, "old")); vn, ln = run(c, a.new, os.path.join(a.out, "new"))
        name = os.path.relpath(c, os.path.join(HERE, "cases"))
        if vo == vn and lo == ln: same += 1
        else: diffs.append((name, vo, vn, [l for l in ln if l not in lo][:2], [l for l in lo if l not in ln][:2]))
    print("identical verdict and output: %d / %d" % (same, len(cases)))
    for name, vo, vn, added, gone in diffs:
        print("DIFF %-46s %s -> %s" % (name, vo, vn))
        for l in gone: print("      old: %s" % l[:110])
        for l in added: print("      new: %s" % l[:110])
main()
