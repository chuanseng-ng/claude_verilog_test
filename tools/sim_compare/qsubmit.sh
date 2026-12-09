#!/usr/bin/env bash
# Submit every given case to the queue for each simulator (no exclusivity).
#   qsubmit.sh [-t tag] case1.sv case2.sv ...
# Results land in $SIM_COMPARE_OUT/<tag>/results.jsonl (default /nobackup/cng11/xezim_eval) ; job logs in .../<tag>/jobs/.
set -uo pipefail
tag="$(date +%Y%m%d-%H%M)"
[ "${1:-}" = "-t" ] && { tag="$2"; shift 2; }
W="$(cd "$(dirname "$0")" && pwd)"; R="${SIM_COMPARE_OUT:-/nobackup/cng11/xezim_eval}/$tag"; mkdir -p "$R/jobs"
declare -A Q=( [xezim]=q1 [vcs]=vcs [xrun]=nc_verilog )
for c in "$@"; do
  n="$(basename "$c" .sv)"
  for s in xezim vcs xrun; do
    bsub -q "${Q[$s]}" -J "sc_${n}_${s}" -R "P>=16 && NMEM>12000" -o "$R/jobs/${n}_${s}.out" -wd "$W" \
      python3 run_case.py "$(readlink -f "$c")" --sim "$s" --out "$R/res" --json "$R/results.jsonl" | tail -1
  done
done
echo "results: $R/results.jsonl"
