#!/usr/bin/env bash
# A3: how does each tool classify each seeded defect at compile/elaboration time?
# ERR = error text or nonzero exit, WARN = warning text only, SILENT = neither.
# Usage: seeded_probe.sh [outdir]
X=/home/cng11/Github/xezim/target/release/xezim
here="$(cd "$(dirname "$0")" && pwd)"; O="${1:-${SIM_COMPARE_OUT:-/nobackup/cng11/xezim_eval}/seeded}"; mkdir -p "$O"; cd "$O"
cls(){ # $1=rc $2=logfile $3=error-regex $4=warn-regex
  if [ "$1" -ne 0 ] || grep -Eq "$3" "$2"; then echo ERR
  elif grep -Eqi "$4" "$2"; then echo WARN; else echo SILENT; fi; }
printf "%-22s %-8s %-8s %-8s\n" case xezim vcs xrun
for f in "$here"/seeded/*.sv; do
  n=$(basename "$f" .sv)
  timeout 60 "$X" --compile "$f" -s tb > "$n.x.log" 2>&1; rx=$?
  timeout 300 vcs -full64 -sverilog -timescale=1ns/1ps -top tb "$f" -o "simv_$n" -l "$n.v.log" > "$n.v.out" 2>&1; rv=$?; cat "$n.v.out" >> "$n.v.log"
  timeout 120 xrun -64bit -sv -elaborate -timescale 1ns/1ps -top tb "$f" -l "$n.r.log" > "$n.r.out" 2>&1; rr=$?; cat "$n.r.out" >> "$n.r.log"
  printf "%-22s %-8s %-8s %-8s\n" "$n" \
    "$(cls $rx $n.x.log '(^|[ :])error:|Simulation error' '[1-9][0-9]* warning|warning:')" \
    "$(cls $rv $n.v.log '^Error-|Error-\[' 'Warning-')" \
    "$(cls $rr $n.r.log '\*E,' '\*W,')"
done
