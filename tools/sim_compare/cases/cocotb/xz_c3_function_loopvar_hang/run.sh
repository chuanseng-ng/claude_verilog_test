#!/bin/bash
# usage: run.sh xezim|vcs|xcelium [top]     (default top: repro; also ctrl_literal, ctrl_rename)
# Each simulator gets its OWN documented command line.  A hang shows as rc=124 (20 s timeout).
SIM=${1:-xezim}; TOP=${2:-repro}; HERE=$(cd "$(dirname "$0")" && pwd)
B=${B:-/nobackup/cng11/xezim_a11/repro/xz_c3_${SIM}_$TOP}; mkdir -p $B; cd $B
case $SIM in
  xezim)   timeout 20 ${XEZIM_BIN:-xezim} --sv2017 $HERE/repro.sv -s $TOP ;;
  vcs)     vcs -licwait 5 -sverilog -full64 $HERE/repro.sv -top $TOP -o simv > vcs_compile.log 2>&1 && timeout 20 ./simv ;;
  xcelium) timeout 60 xrun -sv -nocopyright $HERE/repro.sv -top $TOP ;;
esac
echo "rc=$?"
