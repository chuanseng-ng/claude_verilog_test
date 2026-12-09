#!/usr/bin/env python3
"""Run every xezim issue repro on an OLD and a NEW xezim binary and print before/after.

  retest_repros.py --old OLD_BIN --new NEW_BIN [--out DIR]

xezim only: the reference simulators were not changed, so their earlier results stand. Each item
uses xezim's own documented command line. Python 3.6 compatible. Outputs go under --out
(default /nobackup/cng11/xezim_eval/retest)."""
import argparse, json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
C = os.path.join(HERE, "cases")
UVM_DIR = "/home/cng11/Github/xezim/target/uvm-checkout"

def sh(cmd, cwd=None, timeout=60, env=None):
    e = dict(os.environ); e.update(env or {}); e["LC_ALL"] = "C"
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, env=e)
        return p.returncode, p.stdout.decode("utf-8", "replace"), time.time() - t0
    except subprocess.TimeoutExpired as ex:
        return 124, (ex.stdout or b"").decode("utf-8", "replace"), time.time() - t0

def case_item(path, tag):
    def f(xbin, out):
        rc, text, _ = sh([sys.executable, os.path.join(HERE, "run_case.py"), path, "--sim", "xezim",
                          "--out", os.path.join(out, "cases_" + tag), "--json", os.path.join(out, "rows_%s.jsonl" % tag)],
                         timeout=300, env={"XEZIM_BIN": xbin})
        m = re.search(r"\s(PASS|FAIL|ERROR|TIMEOUT|XFAIL-OK|HARNESS-BROKEN|MISSING)\s", text)
        return (m.group(1) if m else "UNKNOWN"), ""
    return f

def c3(xbin, out):
    d = os.path.join(C, "cocotb/xz_c3_function_loopvar_hang")
    res = []
    for top in ("repro", "ctrl_literal", "ctrl_rename"):
        rc, t, _ = sh([xbin, "--simulate", os.path.join(d, "repro.sv"), "-s", top, "--max-time", "100000000000"], timeout=30)
        res.append("%s:%s" % (top, "ok" if re.search(r"finished r=2", t) else ("HANG" if rc == 124 else "rc%d" % rc)))
    return ("OK" if all(r.endswith("ok") for r in res) else "STILL-FAILS"), " ".join(res)

def end_time(xbin, out):
    ev = []
    for f in ("long.sv", "hang.sv"):
        rc, t, _ = sh([xbin, "--simulate", os.path.join(C, "cli", f), "--max-time", "100000000"], timeout=60)
        m = re.search(r"finished at time (\d+)", t)
        ev.append("%s:%s" % (f, m.group(1) if m else "?"))
    return "INFO", " ".join(ev)

def u1(xbin, out):
    d = os.path.join(C, "upf/repro/xz_u1_root_scope_dot")
    rc, t, _ = sh([xbin, "--simulate", "-s", "top", "--upf", "repro.upf", "--upf-top", "/top", "repro.sv"], cwd=d, timeout=60)
    return ("STILL-FAILS" if "glue failed to parse" in t else "OK"), ("rc=%d" % rc)

def u2(xbin, out):
    d = os.path.join(C, "upf/repro/xz_u2_retained_write_while_off")
    rc, t, _ = sh([xbin, "--simulate", "-s", "tb", "--upf", "repro.upf", "--upf-top", "/tb/u", "-D", "XEZIM", "repro.sv",
                   "--max-time", "100000000"], cwd=d, timeout=60)
    m = re.search(r"after power-up: q=([01xz]+)", t)
    q = m.group(1) if m else "?"
    return ("OK" if q == "1010" else "STILL-DIVERGES"), "q=%s (VCS 1010)" % q

def l8(xbin, out):
    f = os.path.join(C, "lang/repro_uvm/xz_l8_factory_find_wrapper.sv")
    rc, t, _ = sh([xbin, "--simulate", "-uvm", "-s", "t", f, "--max-time", "1000000000"], timeout=120,
                  env={"XEZIM_UVM_DIR": UVM_DIR, "XEZIM_UVM_VERSION": "1800.2-2017"})
    lines = [l.strip() for l in t.splitlines() if l.startswith("find_wrapper_by_name") or l.startswith("TEST ")]
    nonesuch = [l for l in lines if l.startswith("find_wrapper_by_name(nonesuch)=")]
    if any(l == "TEST PASS" for l in lines): v = "OK"
    elif any(l == "TEST FAIL" for l in lines): v = "STILL-FAILS"
    elif nonesuch and not nonesuch[0].endswith("=null"): v = "STILL-FAILS"   # non-null handle for an unregistered name
    elif nonesuch: v = "OK"
    else: v = "UNKNOWN"
    return v, "; ".join(lines[:3])

def c2(xbin, out):
    d = os.path.join(C, "cocotb/xz_c2_top_port_2d_packed_vpi_write")
    env = os.path.join(HERE, "../eda/sim_env.sh")
    rc, t, _ = sh(["bash", "-c", "source %s >/dev/null 2>&1; B=%s/c2_%s bash %s/run.sh xezim" %
                   (env, out, os.path.basename(os.path.dirname(xbin)) + str(abs(hash(xbin)) % 1000), d)],
                  timeout=300, env={"XEZIM_BIN": xbin, "SIM_ENV_QUIET": "1"})
    m = re.findall(r"(y[123] = \S+|PASS=\d+|FAIL=\d+|TESTS=\d+ PASS=\d+ FAIL=\d+)", t)
    fails = re.search(r"FAIL=(\d+)", t)
    verdict = "OK" if fails and fails.group(1) == "0" else ("STILL-FAILS" if fails else "UNKNOWN")
    return verdict, " ".join(m[:4])

def build_items():
    I = []
    I.append(("XZ-C3", "function loop var hang", c3))
    I.append(("XZ-C2", "VPI write 2D packed port", c2))
    I.append(("XZ-007", "end time of cut-off run", end_time))
    I.append(("XZ-U1", "UPF root scope {.}", u1))
    I.append(("XZ-U2", "retained write while off", u2))
    I.append(("XZ-L8", "UVM find_wrapper_by_name", l8))
    for n, nm in (("1", "xz_l1_class_scope_new"), ("2", "xz_l2_scope_randomize_with"), ("3", "xz_l3_wait_fork_grandchild"),
                  ("4", "xz_l4_fmt_zero_pad"), ("5", "xz_l5_undeclared_method"), ("6", "xz_l6_queue_of_queues_concat"),
                  ("7", "xz_l7_disable_block_label_in_forever")):
        I.append(("XZ-L" + n, nm[6:], case_item(os.path.join(C, "lang/repro", nm + ".sv"), "L" + n)))
    for n, nm in (("1", "xz_s1_accept_on"), ("2", "xz_s2_implies"), ("3", "xz_s3_nexttime_n"), ("4", "xz_s4_always_range"),
                  ("5", "xz_s5_case_property"), ("6", "xz_s6_accepts_illegal_deferred_action")):
        I.append(("XZ-S" + n, nm[6:], case_item(os.path.join(C, "sva/repro", nm + ".sv"), "S" + n)))
    I.append(("XZ-001", "init + always_ff accepted", case_item(os.path.join(C, "errors/xz001_init_plus_always_ff.sv"), "001")))
    return I

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--old", required=True); ap.add_argument("--new", required=True)
    ap.add_argument("--out", default="/nobackup/cng11/xezim_eval/retest")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    rows = []
    print("%-8s %-30s | %-14s | %-14s | %s" % ("issue", "what", "OLD", "NEW", "evidence (old -> new)"))
    for iid, what, fn in build_items():
        res = {}
        for tag, b in (("old", a.old), ("new", a.new)):
            try: res[tag] = fn(b, os.path.join(a.out, tag))
            except Exception as ex: res[tag] = ("ERROR", str(ex)[:80])
            os.makedirs(os.path.join(a.out, tag), exist_ok=True)
        rows.append({"issue": iid, "what": what, "old": res["old"], "new": res["new"]})
        print("%-8s %-30s | %-14s | %-14s | %s -> %s" % (iid, what[:30], res["old"][0], res["new"][0], res["old"][1][:50], res["new"][1][:60]))
        sys.stdout.flush()
    json.dump(rows, open(os.path.join(a.out, "retest.json"), "w"), indent=1)

if __name__ == "__main__":
    main()
