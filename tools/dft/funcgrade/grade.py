#!/usr/bin/env python3
"""Pick fault ids for fsim and turn its results into detected counts per group and the resulting coverage.

usage: grade.py sample FAULTS.json --per-group N            print a seeded stratified sample of fault ids
       grade.py report FAULTS.json RESULT [RESULT ...]      one row per group; a fault counts if any run found it

A fault record may carry "group"; --base and --total give the coverage before the functional tests.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from collections.abc import Iterable
from pathlib import Path
from typing import Any


def wilson(hit: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95 % Wilson score interval of a fraction."""
    if not n:
        return 0.0, 1.0
    p = hit / n
    mid = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, mid - half), min(1.0, mid + half)


def by_group(faults: list[dict[str, Any]]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for k, f in enumerate(faults):
        out.setdefault(f.get("group", "all"), []).append(k)
    return out


def sample(faults: list[dict[str, Any]], per_group: int, seed: int = 1) -> list[int]:
    rng = random.Random(seed)
    ids: list[int] = []
    for members in by_group(faults).values():
        ids += rng.sample(members, min(per_group, len(members)))
    return sorted(ids)


def detected(results: Iterable[Path]) -> tuple[set[int], set[int], dict[int, str]]:
    """(ids graded, ids detected, detecting pin) over several result files."""
    graded: set[int] = set()
    hits: set[int] = set()
    pins: dict[int, str] = {}
    for path in results:
        for line in path.read_text().splitlines():
            fid, step, pin = line.split()
            graded.add(int(fid))
            if int(step) >= 0:
                hits.add(int(fid))
                pins.setdefault(int(fid), pin)
    return graded, hits, pins


def report(faults: list[dict[str, Any]], results: list[Path], base: float, total: int) -> str:
    graded, hits, pins = detected(results)
    rows = ["group            faults  graded detected  fraction  95% interval"]
    proven, projected = 0, 0.0
    for name, members in by_group(faults).items():
        done = [k for k in members if k in graded]
        hit = sum(k in hits for k in done)
        low, high = wilson(hit, len(done))
        frac = hit / len(done) if done else 0.0
        full = len(done) == len(members)
        span = "complete" if full else f"{low:.3f} - {high:.3f}"
        rows.append(f"{name:15s} {len(members):7d} {len(done):7d} {hit:8d} {frac:9.3f}  {span}")
        proven += hit
        projected += hit if full else frac * len(members)
    rows.append(f"{'total':15s} {len(faults):7d} {len(graded):7d} {proven:8d}")
    rows.append(f"coverage, proven detections only: {base + 100 * proven / total:.3f} % (+{proven})")
    rows.append(f"coverage, projected over the groups: {base + 100 * projected / total:.3f} % (+{projected:.0f})")
    count: dict[str, int] = {}
    for pin in pins.values():
        key = pin.split("[")[0]
        count[key] = count.get(key, 0) + 1
    rows.append("first detecting pin: " + " ".join(f"{k}={v}" for k, v in sorted(count.items(), key=lambda kv: -kv[1])))
    return "\n".join(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("sample", "report"))
    ap.add_argument("faults", type=Path)
    ap.add_argument("results", type=Path, nargs="*")
    ap.add_argument("--per-group", type=int, default=150)
    ap.add_argument("--base", type=float, default=0.0)
    ap.add_argument("--total", type=int, default=1)
    args = ap.parse_args()
    faults = json.loads(args.faults.read_text())
    if args.mode == "sample":
        print("\n".join(map(str, sample(faults, args.per_group))))
    else:
        print(report(faults, args.results, args.base, args.total))


if __name__ == "__main__":
    main()
