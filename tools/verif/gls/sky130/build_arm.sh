#!/usr/bin/env bash
# Build one arm of the bead-dud4 differential with Verilator.
#
#   build_arm.sh rtl  <outdir>                 RTL arm   (pinned-commit RTL tree)
#   build_arm.sh gate <outdir> [netlist.v]     gate arm  (Sky130 macro netlist)
#
# Both arms compile the SAME testbench (tb_sky130_cpu_check.sv) and the SAME
# SRAM behavioural model (sim/sky130_sram_1kbyte_1rw1r_32x256_8.sv, the model
# the cache RTL is simulated with under +define+SRAM_SKY130). They differ only
# in what implements rv32i_cpu_top.
#
# Environment (defaults match the dud4 session; override as needed):
#   RTL_ROOT   tree containing rtl/ and sim/ at the commit the netlist was
#              synthesised from (default: extracted by extract_rtl.sh)
#   NETLIST    gate netlist (default: gunzip of pnr/sky130/cpu/macro/rv32i_cpu_top.nl.v.gz)
#   PDK_VLOG   sky130_fd_sc_hd/verilog dir of the PDK (functional models)
#   VERILATOR_BIN / VERILATOR_ROOT   Verilator install (5.048 used)
#   RESET_PC   8 hex digits. Unset: tools/verif/cpu_reset_pc.py gives it (rtl: from the CPU config;
#              gate: the netlist must agree with that config). run_arm.sh puts the ROM at this address.
# Doc: tm:mod:cpu-reset-pc
set -euo pipefail
ARM="$1"
OUT="$2"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../../../.." && pwd)"

VBIN="${VERILATOR_BIN:-/nix/store/xjx9zx3vaz367c7lbnvsd1isvqfkmgg7-verilator-5.048/bin/verilator}"
export VERILATOR_ROOT="${VERILATOR_ROOT:-/nix/store/xjx9zx3vaz367c7lbnvsd1isvqfkmgg7-verilator-5.048/share/verilator}"
# VERILATOR_BIN is ALSO the variable verilator's own wrapper script reads as the path of the real
# binary; leaving it exported makes the wrapper re-exec itself forever. Keep it script-local.
unset VERILATOR_BIN
PDK_VLOG="${PDK_VLOG:-$HOME/.ciel/ciel/sky130/versions/0fe599b2afb6708d281543108caf8310912f54af/sky130A/libs.ref/sky130_fd_sc_hd/verilog}"
RTL_ROOT="${RTL_ROOT:-/nobackup/claude_sim_build/dud4/rtl_5c49ddf}"
SRAM_MODEL="$RTL_ROOT/sim/sky130_sram_1kbyte_1rw1r_32x256_8.sv"
TB="$HERE/tb_sky130_cpu_check.sv"

mkdir -p "$OUT"
rm -f "$OUT/reset_pc"
if [ -z "${RESET_PC:-}" ]; then
  RESET_ARGS=()
  [ "$ARM" != gate ] || RESET_ARGS=(--netlist "${3:-${NETLIST:-/nobackup/claude_sim_build/dud4/rv32i_cpu_top.nl.v}}")
  RESET_PC="$(python3 "$REPO/tools/verif/cpu_reset_pc.py" ${RESET_ARGS[@]+"${RESET_ARGS[@]}"})"
fi
# Optional probes: PROBE_FILE=<path from gen_probes.py> adds hierarchical taps
# (ID/EX register + regfile storage) under the same names in both arms.
PROBE=()
[ -n "${PROBE_FILE:-}" ] && PROBE=("-DPROBE_FILE=\"$PROBE_FILE\"")
COMMON=(--binary --timing -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD --build-jobs 2
        --top-module tb_sky130_cpu_check -o Vtb ${PROBE[@]+"${PROBE[@]}"})

case "$ARM" in
  rtl)
    R="$RTL_ROOT/rtl"
    # Same file list/order as pnr/sky130/cpu/config.json VERILOG_FILES (unchanged
    # between the netlist's source commit and HEAD), minus the SRAM stub.
    SRC=(
      "$R/soc/axi_pkg.sv" "$R/soc/soc_addr_map_pkg.sv"
      "$R/cpu/core/rv32i_pipeline_pkg.sv" "$R/mem/rv32i_cache_pkg.sv"
      "$R/soc/dft/mem_collar.sv" "$R/soc/dft/mbist_ctrl.sv"
      $([ ! -f "$R/soc/dft/sram_obs.sv" ] || echo "$R/soc/dft/sram_obs.sv")
      $([ ! -f "$R/soc/dft/sram_dout_bypass.sv" ] || echo "$R/soc/dft/sram_dout_bypass.sv")
      "$R/cpu/core/rv32i_alu.sv" "$R/cpu/core/rv32i_branch_comp.sv"
      "$R/cpu/core/rv32i_imm_gen.sv" "$R/cpu/core/rv32i_regfile.sv"
      "$R/cpu/core/rv32i_decode.sv" "$R/cpu/core/rv32i_forwarding_unit.sv"
      "$R/cpu/core/rv32i_hazard_unit.sv" "$R/cpu/core/rv32i_interrupt_ctrl.sv"
      "$R/cpu/core/rv32i_csr_file.sv"
      "$R/cpu/core/pipeline/rv32i_pipeline_if.sv" "$R/cpu/core/pipeline/rv32i_pipeline_id.sv"
      "$R/cpu/core/pipeline/rv32i_pipeline_ex.sv" "$R/cpu/core/pipeline/rv32i_pipeline_ex1c.sv"
      "$R/cpu/core/pipeline/rv32i_pipeline_ex1b.sv" "$R/cpu/core/pipeline/rv32i_pipeline_ex2.sv"
      "$R/cpu/core/pipeline/rv32i_pipeline_mem.sv" "$R/cpu/core/pipeline/rv32i_pipeline_wb.sv"
      "$R/mem/rv32i_icache.sv" "$R/mem/rv32i_dcache.sv" "$R/mem/rv32i_cache_arbiter.sv"
      "$R/cpu/core/rv32i_core.sv" "$R/cpu/rv32i_cpu_top.sv"
      "$SRAM_MODEL" "$TB"
    )
    "$VBIN" "${COMMON[@]}" +define+SRAM_SKY130 "+define+CPU_RESET_PC=32'h$RESET_PC" -I"$R/cpu/core" -I"$R/mem" -I"$R/soc" \
      --Mdir "$OUT/obj" "${SRC[@]}" 2>&1 | tee "$OUT/build.log" | tail -5
    ;;
  gate)
    NETLIST="${3:-${NETLIST:-/nobackup/claude_sim_build/dud4/rv32i_cpu_top.nl.v}}"
    if [ "${CONB_FIX:-0}" = 1 ]; then
      sed 's/sky130_fd_sc_hd__conb_1 /dud4_conb /' "$NETLIST" > "$OUT/netlist.conbfix.v"
      NETLIST="$OUT/netlist.conbfix.v"
      EXTRA_V="$HERE/conb_model.v"
    fi
    "$VBIN" "${COMMON[@]}" -DFUNCTIONAL '-DUNIT_DELAY=' ${EXTRA_V:-} \
      --Mdir "$OUT/obj" "$PDK_VLOG/primitives.v" "$PDK_VLOG/sky130_fd_sc_hd.v" \
      "$SRAM_MODEL" "$NETLIST" "$TB" 2>&1 | tee "$OUT/build.log" | tail -5
    ;;
  *) echo "usage: $0 rtl|gate <outdir> [netlist]" >&2; exit 2 ;;
esac
echo "$RESET_PC" > "$OUT/reset_pc"
ls -la "$OUT/obj/Vtb"
