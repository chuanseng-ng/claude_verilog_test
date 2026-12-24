#!/usr/bin/env python3
"""Audited stuck-at test coverage of a cell-pin ATPG run, fabric and CPU macro apart, with the dropped faults.

usage: coverage_split.py --cut-sites cut_sites.txt --status status.txt --analysis analysis.json [--out split.json]
                         [--baseline-status status.txt] [--dropped dropped_faults.tsv --recheck dropped_audit.json]
                         [--mode observed|scanned] [--skip-class CLASS] [--cpu-prefix u_cpu.]

Counting rules, per domain (a domain is the instance path in the site name):
  credited   detected faults, untestable scan-pin faults (chain test) and the scan-shift buffer share of the untestable
             faults (chain test)
  against    the artifact share of the untestable faults (they are untestable only because of the cut), unresolved and
             undetected faults, faults that are untestable in --status and were not in --baseline-status, and every dropped
             fault of --dropped that is testable or unknown in --mode
  test coverage = credited / (credited + against)
The artifact and scan-shift shares are estimates from the stratified sample of untestable_audit.py, scaled to the
untestable count of the domain; the interval is a bootstrap of that sample (with no artifact in the sample, the lower
end is the Wilson bound of the artifact share).  All other terms are counts.  A sampled fault
that --recheck finds testable counts as an artifact.  A listed site that is also in --dropped is wired wrongly in the
ATPG cut (the D pin of a hold-masked flop): its graded status is not used.

Doc: tm:ch:dft-architecture:1823-flat-atpg
"""

import argparse
import collections
import json
import random
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cellpin_report import SCAN_PATH_PINS, pin_of  # noqa: E402
from untestable_audit import TAIL, codes_by_index, wilson  # noqa: E402

DEFAULT_MODE = "scanned"  # the counting rule of record


def domain_of(site: str, cpu_prefix: str) -> str:
    """By the site name.  An empty prefix is a run on the macro alone: every site, port names included, is its own."""
    return "cpu" if not cpu_prefix or site.startswith("u_dut." + cpu_prefix) else "fab"


def count(sites: Sequence[str], st: Sequence[str], moved: Set[str], cpu_prefix: str) -> Dict[str, Dict[str, int]]:
    """Per domain: faults by status; `U` is the untestable count without the scan-path pins, which is `SPU`."""
    out: Dict[str, Dict[str, int]] = {}
    for k, code in enumerate(st):
        site = sites[k // 2]
        if site in moved:
            continue
        c = out.setdefault(domain_of(site, cpu_prefix), collections.Counter())
        c["F"] += 1
        c["SPU" if code == "U" and pin_of(site) in SCAN_PATH_PINS else code] += 1
    return out


def sample_of(analysis: Dict, sites: Sequence[str], st: Sequence[str], moved: Set[str], recheck: Sequence[Dict],
              cpu_prefix: str) -> Tuple[Dict[str, int], Dict[str, List[Tuple[str, str]]]]:
    """(stratum sizes, stratum -> [(domain, group)]).  The moved sites leave the population and the sample."""
    sizes = {s["name"]: s["N"] for s in analysis["strata"]}
    for k, code in enumerate(st):
        site = sites[k // 2]
        if code == "U" and site in moved and pin_of(site) not in SCAN_PATH_PINS:
            sizes[pin_of(site) if pin_of(site) in sizes else TAIL] -= 1
    testable = {(r["site"], r["stuck"]) for r in recheck if r["verdict"] == "testable"}
    by: Dict[str, List[Tuple[str, str]]] = collections.defaultdict(list)
    for r in analysis["records"]:
        if r.get("control") or r["site"] in moved:
            continue
        group = r["group"]
        if group != "scan-path" and (r["site"], r["stuck"]) in testable:
            group = "artifact"
        by[r["stratum"]].append((domain_of(r["site"], cpu_prefix), group))
    return sizes, by


def estimate(sizes: Dict[str, int], sample: Dict[str, List[Tuple[str, str]]]) -> Dict[Tuple[str, str], float]:
    """(domain, group) -> faults, each sampled fault standing for N_h / n_h faults of its stratum."""
    out: Dict[Tuple[str, str], float] = collections.defaultdict(float)
    for name, recs in sample.items():
        for key in recs:
            out[key] += sizes[name] / len(recs)
    return out


def coverage(c: Dict[str, int], base_u: int, est: Dict[Tuple[str, str], float], dom: str, added: int) -> Dict[str, float]:
    total = sum(v for (d, _), v in est.items() if d == dom)
    scale = base_u / total if total else 0.0
    art, shift = est.get((dom, "artifact"), 0.0) * scale, est.get((dom, "scan-path"), 0.0) * scale
    new_u = c.get("U", 0) - base_u
    credited = c.get("D", 0) + c.get("SPU", 0) + shift
    against = art + new_u + c.get("R", 0) + c.get("N", 0) + added
    return {"test_coverage_pct": 100 * credited / (credited + against),
            "no_shift_credit_pct": 100 * (credited - shift) / (credited + against),
            "artifact": art, "scan_shift": shift, "new_untestable": new_u, "unresolved": c.get("R", 0) + c.get("N", 0),
            "dropped_testable": added, "detected": c.get("D", 0), "untestable": c.get("U", 0)}


def split(sites: Sequence[str], st: Sequence[str], analysis: Dict, base: Optional[Sequence[str]] = None,
          dropped: Sequence[Dict[str, str]] = (), recheck: Sequence[Dict] = (), mode: str = DEFAULT_MODE,
          skip: Sequence[str] = (), cpu_prefix: str = "u_cpu.", boot: int = 4000, seed: int = 244) -> Dict[str, Dict]:
    """Domain -> coverage terms and the 95 % bootstrap interval of the sampled share."""
    base = st if base is None else base
    moved = {r["site"] for r in dropped} & set(sites)
    added: Dict[str, int] = collections.Counter()
    for r in dropped:
        if r[mode] != "redundant" and r["class"] not in skip:
            added["cpu" if r["inst"].startswith(cpu_prefix) else "fab"] += 1
    cnt = count(sites, st, moved, cpu_prefix)
    base_cnt = count(sites, base, moved, cpu_prefix)
    sizes, sample = sample_of(analysis, sites, base, moved, recheck, cpu_prefix)
    point = estimate(sizes, sample)
    out = {d: coverage(cnt[d], base_cnt[d].get("U", 0), point, d, added.get(d, 0)) for d in cnt}
    rng = random.Random(seed)
    draws: Dict[str, List[float]] = {d: [] for d in cnt}
    for _ in range(boot):
        est = estimate(sizes, {h: rng.choices(v, k=len(v)) for h, v in sample.items()})
        for d in cnt:
            draws[d].append(coverage(cnt[d], base_cnt[d].get("U", 0), est, d, added.get(d, 0))["test_coverage_pct"])
    for d, v in draws.items():
        v.sort()
        n = sum(dom == d for recs in sample.values() for dom, _ in recs)
        lo, r = v[int(0.025 * boot)], out[d]
        if n and not r["artifact"]:  # a bootstrap of no artifact has no width: use the Wilson bound of 0 out of n
            upper = wilson(0, n)[1] * base_cnt[d].get("U", 0)
            credited = cnt[d].get("D", 0) + cnt[d].get("SPU", 0) + r["scan_shift"]
            lo = 100 * credited / (100 * credited / r["test_coverage_pct"] + upper)
        r.update(lo=lo, hi=v[int(0.975 * boot) - 1], samples=n)
    return out


def read_dropped(path: Path) -> List[Dict[str, str]]:
    lines = Path(path).read_text().splitlines()
    head = lines[0].split("\t")
    return [dict(zip(head, ln.split("\t"))) for ln in lines[1:]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut-sites", required=True)
    ap.add_argument("--status", required=True)
    ap.add_argument("--analysis", required=True)
    ap.add_argument("--baseline-status", help="the run that --analysis sampled, when --status is a later one")
    ap.add_argument("--dropped", help="dropped_faults.tsv of dropped_audit.py")
    ap.add_argument("--recheck", help="dropped_audit.json of dropped_audit.py")
    ap.add_argument("--mode", choices=("observed", "scanned"), default=DEFAULT_MODE,
                    help="scanned (default): a dropped fault does not count only if it is redundant with its capture observed "
                         "and the excluded flops controllable; observed: the excluded flops stay tied")
    ap.add_argument("--skip-class", action="append", default=[])
    ap.add_argument("--cpu-prefix", default="u_cpu.")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    sites = Path(a.cut_sites).read_text().split()

    def status(path: str) -> List[str]:
        return codes_by_index(Path(path).read_text().split("\n"), 2 * len(sites))

    res = split(sites, status(a.status), json.loads(Path(a.analysis).read_text()),
                status(a.baseline_status) if a.baseline_status else None,
                read_dropped(Path(a.dropped)) if a.dropped else (),
                json.loads(Path(a.recheck).read_text())["recheck"][a.mode] if a.recheck else (),
                a.mode, a.skip_class, a.cpu_prefix)
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1))
    for d, r in res.items():
        print(f"{d}: test coverage {r['test_coverage_pct']:.3f} % (95 % {r['lo']:.3f} to {r['hi']:.3f}); "
              f"no shift-buffer credit {r['no_shift_credit_pct']:.3f} %; counted: artifact {r['artifact']:.0f} (estimate), "
              f"dropped {r['dropped_testable']}, newly untestable {r['new_untestable']}, unresolved {r['unresolved']}; "
              f"{r['samples']} sampled faults")
    return 0


if __name__ == "__main__":
    sys.exit(main())
