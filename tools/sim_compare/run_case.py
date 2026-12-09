#!/usr/bin/env python3
"""Run one self-checking SystemVerilog case on xezim, VCS and/or xrun.

A case is a .sv file whose first lines carry a header, e.g.

    // SIMCASE top=tb defines=FOO,BAR plusargs=+x=1 timeout=60 expect=pass
    // SIMCASE files=other.sv,more.sv         (relative to the case file)

Verdict (never inferred from the exit code alone):
    PASS     exactly the marker 'TEST PASS' seen, no 'TEST FAIL', tool clean
    FAIL     'TEST FAIL' seen, or expect=fail case did not fail
    TIMEOUT  wall-clock limit hit
    ERROR    compile/elab error, tool crash, or no marker at all
    MISSING  simulator binary not found

expect=fail marks a negative control: FAIL is then the *correct* outcome and
is reported as XFAIL-OK; a PASS there is reported as HARNESS-BROKEN.

Usage:
    run_case.py CASE.sv [--sim xezim,vcs,xrun] [--out DIR] [--json FILE]
"""
import argparse
import json
import os
import re
import resource
import shlex
import subprocess
import sys
import time
from pathlib import Path

XEZIM_BIN = os.environ.get(
    "XEZIM_BIN", "/home/cng11/Github/xezim/target/release/xezim"
)
SIMS = ("xezim", "vcs", "xrun")
# Extra seconds granted to the first command, which includes compilation for
# vcs (separate vcs step) and xrun (single compile+elab+run command). The case
# header 'timeout' therefore bounds the RUN phase, not tool start-up.
COMPILE_ALLOW = {"xezim": 0, "vcs": 300, "xrun": 120}
HEADER_RE = re.compile(r"^\s*//\s*SIMCASE\s+(.*)$")


def parse_header(path):
    spec = {"top": "tb", "defines": [], "plusargs": [], "timeout": 120,
            "expect": "pass", "files": [], "sv2017": False}
    for line in path.read_text().splitlines()[:30]:
        m = HEADER_RE.match(line)
        if not m:
            continue
        for tok in shlex.split(m.group(1)):
            key, _, val = tok.partition("=")
            if key in ("defines", "plusargs", "files"):
                spec[key] += [v for v in val.split(",") if v]
            elif key == "timeout":
                spec[key] = int(val)
            elif key == "sv2017":
                spec[key] = val == "1"
            elif key in ("top", "expect"):
                spec[key] = val
    return spec


def commands(sim, srcs, spec, wd):
    top, defs, plus = spec["top"], spec["defines"], spec["plusargs"]
    if sim == "xezim":
        c = [XEZIM_BIN, "--simulate", *srcs, "-s", top,
             "--max-time", "1000000000000"]
        if spec["sv2017"]:
            c.append("--sv2017")
        c += [f"-D{d}" for d in defs] + plus
        return [c]
    if sim == "vcs":
        comp = ["vcs", "-full64", "-sverilog", "-timescale=1ns/1ps",
                "-top", top, "-o", str(wd / "simv"), "-l", str(wd / "compile.log"),
                *[f"+define+{d}" for d in defs], *srcs]
        return [comp, [str(wd / "simv"), "-l", str(wd / "run.log"), *plus]]
    if sim == "xrun":
        return [["xrun", "-64bit", "-sv", "-timescale", "1ns/1ps", "-top", top,
                 "-l", str(wd / "xrun.log"), "-xmlibdirname", str(wd / "xcelium.d"),
                 *[f"+define+{d}" for d in defs], *plus, *srcs]]
    raise ValueError(sim)


def verdict(text, rc, timed_out, expect):
    if timed_out:
        return "TIMEOUT"
    if "TEST FAIL" in text:
        got = "FAIL"
    elif re.search(r"^\s*(#\s*)?TEST PASS\s*$", text, re.M) and rc == 0:
        got = "PASS"
    else:
        got = "ERROR"
    if expect == "fail":
        return {"FAIL": "XFAIL-OK", "PASS": "HARNESS-BROKEN"}.get(got, got)
    return got


def run_one(case, sim, outdir):
    spec = parse_header(case)
    wd = outdir / case.stem / sim
    wd.mkdir(parents=True, exist_ok=True)
    srcs = [str(case)] + [str((case.parent / f).resolve()) for f in spec["files"]]
    cmds = commands(sim, srcs, spec, wd)
    exe = XEZIM_BIN if sim == "xezim" else sim
    if not (os.path.isfile(exe) or any(
            os.access(os.path.join(p, exe), os.X_OK)
            for p in os.environ["PATH"].split(":"))):
        return {"case": case.stem, "sim": sim, "verdict": "MISSING"}
    text, rc, timed_out = "", 0, False
    t0 = time.time()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    load = os.getloadavg()[0]
    for idx, cmd in enumerate(cmds):
        limit = spec["timeout"] + (COMPILE_ALLOW[sim] if idx == 0 else 0)
        try:
            env = dict(os.environ)
            env["LC_ALL"] = "C"
            p = subprocess.run(cmd, cwd=str(wd), stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, universal_newlines=True,
                               timeout=limit, env=env)
            text += p.stdout
            rc = p.returncode
        except subprocess.TimeoutExpired as e:
            timed_out = True
            out = e.stdout or ""
            text += out.decode("utf-8", "replace") if isinstance(out, bytes) else out
            break
        if rc != 0:
            break
    wall = time.time() - t0
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    for logname in ("run.log", "xrun.log"):  # tool log files hold the display output
        lf = wd / logname
        if lf.exists():
            text += lf.read_text(errors="replace")
    (wd / "combined.log").write_text(text)
    return {
        "case": case.stem, "sim": sim,
        "verdict": verdict(text, rc, timed_out, spec["expect"]),
        "rc": rc, "wall_s": round(wall, 2),
        "cpu_s": round((after.ru_utime + after.ru_stime)
                       - (before.ru_utime + before.ru_stime), 2),
        "maxrss_mb": round(after.ru_maxrss / 1024),  # high-water of all children so far
        "load1": round(load, 1), "host": os.uname()[1], "ncpu": os.cpu_count(),
        "quiet": load <= 0.25 * (os.cpu_count() or 1),  # LA1 <= 25% of cores
        "log": str(wd / "combined.log"),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("case", type=Path)
    ap.add_argument("--sim", default=",".join(SIMS))
    ap.add_argument("--out", type=Path, default=Path(os.environ.get(
        "SIM_COMPARE_OUT", "/nobackup/cng11/xezim_eval")) / "scratch")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    rows = [run_one(a.case.resolve(), s, a.out.resolve()) for s in a.sim.split(",")]
    for r in rows:
        print(f"{r['case']:<28} {r['sim']:<7} {r['verdict']:<15} "
              f"{r.get('wall_s', '-')!s:>8}s load={r.get('load1', '-')}"
              f"/{r.get('ncpu', '-')} {r.get('host', '')}")
    if a.json:
        with a.json.open("a") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    bad = {"ERROR", "TIMEOUT", "MISSING", "HARNESS-BROKEN"}
    return 1 if any(r["verdict"] in bad for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
