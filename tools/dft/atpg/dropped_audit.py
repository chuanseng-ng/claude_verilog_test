#!/usr/bin/env python3
"""Is a fault that the cell-pin cut drops testable when the capture that the exclusions remove is observed?

usage: dropped_audit.py --cut-dir DIR --full-netlist FILE [...] --out DIR [--analysis analysis.json] [--cpu-prefix u_cpu.]

Every site of site_census.py with class excluded-flop-capture or hold-masked-capture, and the reset logic of the excluded
flops, gets both stuck faults checked on a copy of `cut_raw.blif` (the cut before the dead-logic removal) with
  - the D pin of each hold-masked flop wired to its real driver again,
  - the data and reset nets of each excluded flop as observation points,
in two modes:
  observed  the outputs of the excluded flops stay tied as in the cut
  scanned   these outputs are free inputs too, as if the flops were on the scan chains
A fault is `testable` (random patterns or a SAT vector), `redundant` (no vector exists) or `unknown` (SAT budget).
With --analysis, the sampled kept faults of untestable_audit.py are checked on the same circuits.
Writes dropped_faults.tsv and dropped_audit.json.  Needs python-sat.

Doc: tm:ch:dft-architecture:1823-flat-atpg
"""

import argparse
import gc
import heapq
import json
import random
import re
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_graph as ag  # noqa: E402
import mk_cut  # noqa: E402
import site_census as sc  # noqa: E402

MODES = ("observed", "scanned")
DATA_PINS = ("D", "DE", "RESET_B", "SET_B")
WIDTH = 512  # random patterns tried before SAT
BUF_LINE_RE = re.compile(r"^\.gate (\\?\$_BUF_) A=(\S+) Y=(\S+)$")
CONSTS = {"1'b0": "$false", "1'b1": "$true"}


class Plan(NamedTuple):
    """What the audit needs from the netlists, so that they can be freed before the circuit is loaded."""

    faults: List[Dict]  # one per evaluated site: inst, pin, class, detail, kind, node
    rewire: Dict[str, str]  # pin-buffer output -> new input net
    stems: Dict[str, int]  # stem node of a removed flop output -> tie value
    free_q: Set[str]  # latch outputs of excluded flops that stay in the cut: free inputs
    observe: List[str]  # nets added to the outputs


def _stem(net: str) -> str:
    return "cvtq:" + net


class Resolver:
    """A net of the netlist before the exclusions -> the net of the cut that carries the same signal."""

    def __init__(self, c: sc.Census) -> None:
        self.c = c

    def name(self, net: str) -> str:
        if net in CONSTS:
            return CONSTS[net]
        drv = self.c.full.driver.get(net)
        if drv is None:
            return "u_dut." + net  # a port or a macro output
        inst, _ = drv
        if inst in self.c.excluded and inst not in self.c.cut.cells:
            return _stem(net)
        buf = self.c.buffers.get(drv)
        return buf.site if buf else "u_dut." + net


def make_plan(c: sc.Census, names: Set[str]) -> Plan:
    """`names`: every net of the raw cut, to find a port under its outer name."""
    res = Resolver(c)
    rewire: Dict[str, str] = {}
    stems: Dict[str, int] = {}
    free_q: Set[str] = set()
    observe: Set[str] = set()

    def lookup(net: str) -> str:
        n = res.name(net)
        return n if n in names or n.startswith(("cvtq:", "$")) else (net if net in names else n)

    for inst in sorted(c.excluded):
        cell = c.full.cells[inst]
        for pin in c.full.ports_of(inst)[1]:
            q = cell.pins.get(pin)
            if q is None:
                continue
            if inst in c.cut.cells:
                buf = c.buffers.get((inst, pin))
                if buf:
                    free_q.add(buf.source)
                continue
            if q not in c.cut.ties:
                raise sc.CensusError(f"removed flop {inst}: its output {q} is not tied in the cut netlist")
            stems[_stem(q)] = c.cut.ties[q]
            for load in c.cut.loads.get(q, ()):
                if load in c.buffers:
                    rewire[c.buffers[load].site] = _stem(q)
        for pin in DATA_PINS:
            if pin in cell.pins and not cell.pins[pin].startswith("1'b"):
                observe.add(lookup(cell.pins[pin]))
    for inst in sorted(c.masked):
        buf = c.buffers[(inst, "D")]
        rewire[buf.site] = lookup(c.full.cells[inst].pins["D"])

    faults = []
    for r in c.rows:
        if r["class"] not in ("excluded-flop-capture", "hold-masked-capture") and r["detail"] != "reset of an excluded flop":
            continue
        inst, pin = r["inst"], r["pin"]
        cell = c.full.cells[inst]
        f = {k: r[k] for k in ("site", "inst", "pin", "class", "detail")}
        if inst in c.excluded and pin in c.full.ports_of(inst)[0]:
            # a pin of the excluded flop itself: the pin is the observation point, so only its driver must toggle
            f.update(kind="pin", node=lookup(cell.pins[pin]) if pin in cell.pins else None)
        elif inst in c.excluded and inst not in c.cut.cells:
            q = cell.pins.get(pin)
            f.update(kind="net", node=_stem(q) if q else None)
        else:
            f.update(kind="net", node=r["net"] if r["net"] != "-" else None)
        faults.append(f)
    return Plan(faults, rewire, stems, free_q, sorted(observe))


def build(raw: str, plan: Plan, scanned: bool) -> str:
    """The raw cut with the capture observed (and, for `scanned`, the excluded flop outputs free), lowered to `.names`."""
    lines = raw.replace("\\\n", " ").split("\n")
    free: List[str] = []
    out: List[str] = []
    done: Set[str] = set()
    for ln in lines:
        if ln.startswith(".gate"):
            m = BUF_LINE_RE.match(ln)
            if m and m.group(3) in plan.rewire:
                done.add(m.group(3))
                ln = f".gate {m.group(1)} A={plan.rewire[m.group(3)]} Y={m.group(3)}"
        elif ln.startswith(".latch") and ln.split()[2] in plan.free_q:
            free.append(ln.split()[2])
            continue
        elif ln.startswith(".end"):
            continue
        out.append(ln)
    if done != set(plan.rewire):
        raise sc.CensusError(f"{len(set(plan.rewire) - done)} pin buffers to rewire are not in the cut")
    text, _, _ = mk_cut.lower_gates("\n".join(out))
    extra = []
    for stem, v in plan.stems.items():
        if scanned:
            free.append(stem)
        else:
            extra += [f".names {stem}"] + (["1"] if v else [])
    extra += [".inputs " + " ".join(free)] if free else []
    extra += [".outputs " + " ".join(plan.observe)] if plan.observe else []
    return text + "\n" + "\n".join(extra) + "\n.end\n"


class Circuit:
    """One variant of the cut, with one random simulation that all faults share."""

    def __init__(self, text: str, seed: int = 11) -> None:
        self.b = ag.Blif()
        self.b.parse(text)
        rng = random.Random(seed)
        self.mask = (1 << WIDTH) - 1
        b = self.b
        word = [0] * len(b.name)
        for n in range(len(b.name)):
            if b.gin[n] is None:
                v = b.val[n]
                word[n] = self.mask if v == 1 else (0 if v == 0 else rng.getrandbits(WIDTH))
        for n, name in (("$false", 0), ("$true", self.mask), ("$undef", 0)):
            if n in b.id:
                word[b.id[n]] = name
        for o in b.order:
            word[o] = self._eval(o, word.__getitem__)
        self.word = word

    def _eval(self, o: int, get) -> int:
        b, acc = self.b, 0
        ins = b.gin[o]
        for cube in b.gcub[o]:
            t = self.mask
            for ch, i in zip(cube, ins):  # type: ignore[arg-type]
                if ch == "1":
                    t &= get(i)
                elif ch == "0":
                    t &= get(i) ^ self.mask
            acc |= t
        return acc if b.gph[o] == 1 else acc ^ self.mask

    def random_hit(self, site: int, v: int) -> bool:
        b, word = self.b, self.word
        stuck = self.mask if v else 0
        if stuck == word[site]:
            return False
        if b.obs[site]:
            return True
        faulty = {site: stuck}
        heap = [(b.rank[d], d) for d in b.fo[site] or ()]
        heapq.heapify(heap)
        seen = {d for _, d in heap}
        while heap:
            _, o = heapq.heappop(heap)
            new = self._eval(o, lambda i: faulty.get(i, word[i]))
            if new == word[o]:
                continue
            if b.obs[o]:
                return True
            faulty[o] = new
            for d in b.fo[o] or ():
                if d not in seen:
                    seen.add(d)
                    heapq.heappush(heap, (b.rank[d], d))
        return False

    def testable(self, node: str, v: int) -> str:
        """Verdict for the net `node` stuck at `v`."""
        b = self.b
        site = b.id[node]
        if b.val[site] == v:
            return "redundant"
        if self.random_hit(site, v):
            return "testable"
        fv = b.cone(site, v)
        if not any(b.obs[n] for n in fv):
            return "redundant"
        r = ag.sat_testable(b, site, v, fv)
        if r["result"] == "testable" and not r["verified"]:
            return "unknown"
        return {"testable": "testable", "untestable": "redundant"}.get(r["result"], "unknown")

    def excitable(self, node: str, v: int) -> str:
        """Verdict for a pin that is observed itself and is fed by `node`: can `node` take the value 1-v?"""
        b = self.b
        if node in ("$false", "$true"):
            return "testable" if int(node == "$true") != v else "redundant"
        site = b.id.get(node)
        if site is None:
            return "testable"  # a port that no gate of the cut reads: free
        if b.val[site] == v:
            return "redundant"
        if (self.word[site] ^ (self.mask if v else 0)) & self.mask:
            return "testable"
        return {"yes": "testable", "no": "redundant", "unknown": "unknown"}[ag.sat_excitable(b, site, v)]

    def verdict(self, f: Dict, v: int) -> str:
        if f["node"] is None:
            return "redundant"  # no load and no driver: nothing to observe or to control
        return self.excitable(f["node"], v) if f["kind"] == "pin" else self.testable(f["node"], v)


def audit(cut_dir: Path, full_netlists: Sequence[Path], analysis: Optional[Path] = None, cpu_prefix: str = "u_cpu.",
          log=lambda _m: None) -> Dict:
    """{"observed": [fault], "scanned": [fault], "recheck": {...}, "census": summary}; a fault has site, class, stuck, verdict."""
    cut_dir = Path(cut_dir)
    c = sc.census(cut_dir, full_netlists, cpu_prefix)
    raw = (cut_dir / "cut_raw.blif").read_text()
    names = set(re.findall(r"(?<==)\S+", raw))
    for ln in re.findall(r"^\.(?:inputs|outputs) (.*)$", raw.replace("\\\n", " "), re.M):
        names.update(ln.split())
    plan = make_plan(c, names)
    summary = c.summary
    del c, names
    gc.collect()
    records = []
    if analysis:
        records = [r for r in json.loads(Path(analysis).read_text())["records"] if not r["control"]]
    result: Dict = {"census": summary, "recheck": {m: [] for m in MODES}}
    for mode in MODES:
        circ = Circuit(build(raw, plan, mode == "scanned"))
        missing = sorted({f["node"] for f in plan.faults if f["kind"] == "net" and f["node"] and f["node"] not in circ.b.id})
        if missing:
            raise sc.CensusError(f"{len(missing)} fault sites are not in the circuit, e.g. {missing[:3]}")
        log(f"{mode}: {len(circ.b.name)} nets, {len(plan.faults)} sites")
        out = []
        for i, f in enumerate(plan.faults):
            out += [{**f, "stuck": v, "verdict": circ.verdict(f, v)} for v in (0, 1)]
            if i % 2000 == 1999:
                log(f"{mode}: {i + 1} sites")
        result[mode] = out
        for r in records:
            if r["site"] in circ.b.id and r["site"] not in plan.rewire:
                result["recheck"][mode].append({"k": r["k"], "site": r["site"], "stuck": r["stuck"], "group": r["group"],
                                                "verdict": circ.testable(r["site"], r["stuck"])})
        log(f"{mode}: {len(result['recheck'][mode])} sampled kept faults checked")
        del circ
        gc.collect()
    return result


def counts(faults: Sequence[Dict], cpu_prefix: str = "u_cpu.") -> Dict:
    """class -> domain -> verdict -> faults."""
    out: Dict = {}
    for f in faults:
        cls = f["class"] if f["class"] != "clock-or-reset" else "reset-of-excluded-flop"
        dom = "cpu" if f["inst"].startswith(cpu_prefix) else "rest"
        d = out.setdefault(cls, {}).setdefault(dom, {"testable": 0, "redundant": 0, "unknown": 0})
        d[f["verdict"]] += 1
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut-dir", required=True)
    ap.add_argument("--full-netlist", action="append", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--analysis", help="untestable_audit.py analysis: check its sampled kept faults too")
    ap.add_argument("--cpu-prefix", default="u_cpu.")
    a = ap.parse_args(argv)
    try:
        res = audit(Path(a.cut_dir), [Path(p) for p in a.full_netlist], Path(a.analysis) if a.analysis else None,
                    a.cpu_prefix, log=lambda m: print(m, flush=True))
    except sc.CensusError as e:
        print(f"ERROR: {e}")
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    lines = ["site\tinst\tpin\tclass\tdetail\tstuck\t" + "\t".join(MODES)]
    for o, s in zip(res["observed"], res["scanned"]):
        lines.append("\t".join(str(o[k]) for k in ("site", "inst", "pin", "class", "detail", "stuck"))
                     + f"\t{o['verdict']}\t{s['verdict']}")
    (out / "dropped_faults.tsv").write_text("\n".join(lines) + "\n")
    js = {"census": res["census"], "counts": {m: counts(res[m], a.cpu_prefix) for m in MODES}, "recheck": res["recheck"]}
    (out / "dropped_audit.json").write_text(json.dumps(js, indent=1))
    print(json.dumps(js["counts"], indent=1))
    for m in MODES:
        new = [r for r in res["recheck"][m] if r["verdict"] == "testable"]
        print(f"{m}: {len(new)} of {len(res['recheck'][m])} sampled kept faults are testable, "
              f"{sum(r['group'] == 'artifact' for r in new)} of them already counted as artifacts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
