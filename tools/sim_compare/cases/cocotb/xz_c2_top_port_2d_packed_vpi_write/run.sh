#!/bin/bash
# usage: run.sh xezim|vcs|xcelium   (run from this directory, venv with cocotb 1.9.2 active; vcs/xcelium via the RS queue)
SIM=${1:-xezim}; HERE=$(cd "$(dirname "$0")" && pwd); B=${B:-/nobackup/cng11/xezim_a11/repro/xz_c2_$SIM}; mkdir -p $B; cd $B
if [ "$SIM" = xezim ]; then
  export LD_LIBRARY_PATH=$(dirname $(cocotb-config --libpython)):$(cocotb-config --lib-dir):$LD_LIBRARY_PATH
  MODULE=test_repro TOPLEVEL=dut TOPLEVEL_LANG=verilog PYTHONPATH=$HERE COCOTB_RESULTS_FILE=$B/results.xml \
    ${XEZIM_BIN:-xezim} --sv2017 --vpi-lib $(cocotb-config --lib-name-path vpi vcs) $HERE/dut.sv -s dut > $B/run.log 2>&1; grep -E "y[123] =|PASS|FAIL|TESTS=|rror" $B/run.log | head -20
else
  echo 'include $(shell cocotb-config --makefiles)/Makefile.sim' > $B/Makefile
  # note: cocotb's xrun rule passes -licqueue; the timeout is the guard against a missing licence
  timeout 900 make -C $B SIM=$SIM MODULE=test_repro TOPLEVEL=dut TOPLEVEL_LANG=verilog VERILOG_SOURCES=$HERE/dut.sv PYTHONPATH=$HERE SIM_BUILD=$B/sim_build COCOTB_RESULTS_FILE=$B/results.xml > $B/run.log 2>&1
  grep -E "y[123] =|PASS|FAIL|TESTS=|rror" $B/run.log | head -20
fi
