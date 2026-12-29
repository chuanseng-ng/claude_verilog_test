# sky130_cpu.sdc - Timing constraints for rv32i_cpu_top standalone on Sky130 (Stage 1, clock clk_i)
#
# Scope: pnr/sky130/cpu/config.json sets PNR_SDC_FILE (and the sign-off SDC keys) to this file.
#   sta_load_sky130_soc.tcl uses it as the default SDC for the CPU macro.
# Contents: it extends phase3_cache.sdc with the AXI4 burst ports added in Phase 5 (arlen, arsize, arburst, rlast,
#   awlen, awsize, awburst, wlast). Also clock clk_i and the AXI4 and APB3 delays.
#   The design is the five-stage pipeline with the EX sub-stages, two 4 KB caches, a cache arbiter and the performance counters.
# Inputs: none. All time values in this file are in ns.
# User rules:
#   Constrain every port. The real DRC and LVS run needs all ports constrained for a clean sign-off STA.
#   Sky130 limits this pipeline topology to a documented frequency ceiling. See tm:pd:sky130-cpu-sdc.
# Doc: tm:pd:sky130-cpu-sdc
# Primary clock.
# 50 % duty. The maximum interface delays are fractions of the period; the minimum delays do not depend on it.
# The SRAM macros launch read data on the falling edge, so read data to a capture flop has half a period.
set cvt_period  25.0
# The PnR constraints (sky130_cpu_pnr.sdc) set this before they read this file. Sign-off leaves it at zero.
if {![info exists cvt_hold_guard]} { set cvt_hold_guard 0.0 }
set cvt_io_max  [expr {$cvt_period * 0.15}]
set cvt_apb_max [expr {$cvt_period * 0.2625}]
create_clock -name clk_i -period $cvt_period [get_ports clk_i]

# Clock uncertainty: setup and hold.
set_clock_uncertainty        0.5 [get_clocks clk_i]
set_clock_uncertainty -hold  0.2 [get_clocks clk_i]

# Clock latency (source: external oscillator or SoC PLL)
set_clock_latency -source 1.0 [get_clocks clk_i]


#---------------------------------------------
# Input Constraints — AXI4 channels
#---------------------------------------------
# Max input delay: 15 % of the period (cvt_io_max).

# AXI4-Lite / AXI4 ready signals
set_input_delay -clock clk_i -max $cvt_io_max [get_ports axi_awready_i]
set_input_delay -clock clk_i -max $cvt_io_max [get_ports axi_wready_i]
set_input_delay -clock clk_i -max $cvt_io_max [get_ports axi_arready_i]
set_input_delay -clock clk_i -min [expr {0.5 - $cvt_hold_guard}] [get_ports axi_awready_i]
set_input_delay -clock clk_i -min [expr {0.5 - $cvt_hold_guard}] [get_ports axi_wready_i]
set_input_delay -clock clk_i -min [expr {0.5 - $cvt_hold_guard}] [get_ports axi_arready_i]

# Write response channel
set_input_delay -clock clk_i -max $cvt_io_max [get_ports axi_bresp_i]
set_input_delay -clock clk_i -max $cvt_io_max [get_ports axi_bvalid_i]
set_input_delay -clock clk_i -min [expr {0.5 - $cvt_hold_guard}] [get_ports axi_bresp_i]
set_input_delay -clock clk_i -min [expr {0.5 - $cvt_hold_guard}] [get_ports axi_bvalid_i]

# Read data channel
set_input_delay -clock clk_i -max $cvt_io_max [get_ports {axi_rdata_i[*]}]
set_input_delay -clock clk_i -max $cvt_io_max [get_ports {axi_rresp_i[*]}]
set_input_delay -clock clk_i -max $cvt_io_max [get_ports axi_rvalid_i]
set_input_delay -clock clk_i -min [expr {0.5 - $cvt_hold_guard}] [get_ports {axi_rdata_i[*]}]
set_input_delay -clock clk_i -min [expr {0.5 - $cvt_hold_guard}] [get_ports {axi_rresp_i[*]}]
set_input_delay -clock clk_i -min [expr {0.5 - $cvt_hold_guard}] [get_ports axi_rvalid_i]

# AXI4 burst: rlast (read last beat indicator — input)
set_input_delay -clock clk_i -max $cvt_io_max [get_ports axi_rlast_i]
set_input_delay -clock clk_i -min [expr {0.5 - $cvt_hold_guard}] [get_ports axi_rlast_i]


#---------------------------------------------
# Input Constraints — APB3 Debug Interface
#---------------------------------------------
set_input_delay -clock clk_i -max $cvt_apb_max [get_ports {apb_paddr_i[*]}]
set_input_delay -clock clk_i -max $cvt_apb_max [get_ports apb_psel_i]
set_input_delay -clock clk_i -max $cvt_apb_max [get_ports apb_penable_i]
set_input_delay -clock clk_i -max $cvt_apb_max [get_ports apb_pwrite_i]
set_input_delay -clock clk_i -max $cvt_apb_max [get_ports {apb_pwdata_i[*]}]
set_input_delay -clock clk_i -min [expr {1.0 - $cvt_hold_guard}] [get_ports {apb_paddr_i[*]}]
set_input_delay -clock clk_i -min [expr {1.0 - $cvt_hold_guard}] [get_ports apb_psel_i]
set_input_delay -clock clk_i -min [expr {1.0 - $cvt_hold_guard}] [get_ports apb_penable_i]
set_input_delay -clock clk_i -min [expr {1.0 - $cvt_hold_guard}] [get_ports apb_pwrite_i]
set_input_delay -clock clk_i -min [expr {1.0 - $cvt_hold_guard}] [get_ports {apb_pwdata_i[*]}]


#---------------------------------------------
# Output Constraints — AXI4 channels
#---------------------------------------------

# Write address channel
set_output_delay -clock clk_i -max $cvt_io_max [get_ports {axi_awaddr_o[*]}]
set_output_delay -clock clk_i -max $cvt_io_max [get_ports axi_awvalid_o]
set_output_delay -clock clk_i -min 0.5 [get_ports {axi_awaddr_o[*]}]
set_output_delay -clock clk_i -min 0.5 [get_ports axi_awvalid_o]

# AXI4 burst: write address channel
set_output_delay -clock clk_i -max $cvt_io_max [get_ports {axi_awlen_o[*]}]
set_output_delay -clock clk_i -max $cvt_io_max [get_ports {axi_awsize_o[*]}]
set_output_delay -clock clk_i -max $cvt_io_max [get_ports {axi_awburst_o[*]}]
set_output_delay -clock clk_i -min 0.5 [get_ports {axi_awlen_o[*]}]
set_output_delay -clock clk_i -min 0.5 [get_ports {axi_awsize_o[*]}]
set_output_delay -clock clk_i -min 0.5 [get_ports {axi_awburst_o[*]}]

# Write data channel
set_output_delay -clock clk_i -max $cvt_io_max [get_ports {axi_wdata_o[*]}]
set_output_delay -clock clk_i -max $cvt_io_max [get_ports {axi_wstrb_o[*]}]
set_output_delay -clock clk_i -max $cvt_io_max [get_ports axi_wvalid_o]
set_output_delay -clock clk_i -min 0.5 [get_ports {axi_wdata_o[*]}]
set_output_delay -clock clk_i -min 0.5 [get_ports {axi_wstrb_o[*]}]
set_output_delay -clock clk_i -min 0.5 [get_ports axi_wvalid_o]

# AXI4 burst: wlast (write last beat indicator — output)
set_output_delay -clock clk_i -max $cvt_io_max [get_ports axi_wlast_o]
set_output_delay -clock clk_i -min 0.5 [get_ports axi_wlast_o]

# Write response ready
set_output_delay -clock clk_i -max $cvt_io_max [get_ports axi_bready_o]
set_output_delay -clock clk_i -min 0.5 [get_ports axi_bready_o]

# Read address channel
set_output_delay -clock clk_i -max $cvt_io_max [get_ports {axi_araddr_o[*]}]
set_output_delay -clock clk_i -max $cvt_io_max [get_ports axi_arvalid_o]
set_output_delay -clock clk_i -min 0.5 [get_ports {axi_araddr_o[*]}]
set_output_delay -clock clk_i -min 0.5 [get_ports axi_arvalid_o]

# AXI4 burst: read address channel
set_output_delay -clock clk_i -max $cvt_io_max [get_ports {axi_arlen_o[*]}]
set_output_delay -clock clk_i -max $cvt_io_max [get_ports {axi_arsize_o[*]}]
set_output_delay -clock clk_i -max $cvt_io_max [get_ports {axi_arburst_o[*]}]
set_output_delay -clock clk_i -min 0.5 [get_ports {axi_arlen_o[*]}]
set_output_delay -clock clk_i -min 0.5 [get_ports {axi_arsize_o[*]}]
set_output_delay -clock clk_i -min 0.5 [get_ports {axi_arburst_o[*]}]

# Read data ready
set_output_delay -clock clk_i -max $cvt_io_max [get_ports axi_rready_o]
set_output_delay -clock clk_i -min 0.5 [get_ports axi_rready_o]


#---------------------------------------------
# Output Constraints — APB3 Debug Interface
#---------------------------------------------
set_output_delay -clock clk_i -max $cvt_apb_max [get_ports {apb_prdata_o[*]}]
set_output_delay -clock clk_i -max $cvt_apb_max [get_ports apb_pready_o]
set_output_delay -clock clk_i -max $cvt_apb_max [get_ports apb_pslverr_o]
set_output_delay -clock clk_i -min 1.0 [get_ports {apb_prdata_o[*]}]
set_output_delay -clock clk_i -min 1.0 [get_ports apb_pready_o]
set_output_delay -clock clk_i -min 1.0 [get_ports apb_pslverr_o]


#---------------------------------------------
# Multicycle Paths — APB3 Debug Interface
#---------------------------------------------
set_multicycle_path -setup 2 -to   [get_ports apb_pready_o]
set_multicycle_path -hold  1 -to   [get_ports apb_pready_o]
set_multicycle_path -setup 2 -from [get_ports {apb_paddr_i[*]}] -to [get_ports apb_pslverr_o]
set_multicycle_path -hold  1 -from [get_ports {apb_paddr_i[*]}] -to [get_ports apb_pslverr_o]


#---------------------------------------------
# False Paths
#---------------------------------------------

# Asynchronous reset
set_false_path -from [get_ports rst_n_i]

# Interrupt inputs (synchronisation is inside interrupt_ctrl)
set_false_path -from [get_ports ext_irq_i]
set_false_path -from [get_ports timer_irq_i]

set_false_path -from [get_ports scan_mode_i]
# Scan enable and scan inputs are timed like other inputs, so the macro Liberty carries their setup and hold arcs
# and the flow repairs hold on them.
set_input_delay -clock clk_i -max $cvt_io_max [get_ports {scan_en_i scan_in_i[*]}]
set_input_delay -clock clk_i -min [expr {0.5 - $cvt_hold_guard}] [get_ports {scan_en_i scan_in_i[*]}]
set_false_path -to   [get_ports {scan_out_o[*]}]

# Verification observability outputs
set_false_path -to [get_ports commit_valid_o]
set_false_path -to [get_ports {commit_pc_o[*]}]
set_false_path -to [get_ports {commit_insn_o[*]}]
set_false_path -to [get_ports trap_taken_o]
set_false_path -to [get_ports {trap_cause_o[*]}]

# Debug observability outputs
set_false_path -to [get_ports {debug_rs1_data_o[*]}]
set_false_path -to [get_ports {debug_rs2_data_o[*]}]
set_false_path -to [get_ports debug_branch_taken_o]
set_false_path -to [get_ports debug_take_branch_jump_o]
set_false_path -to [get_ports debug_pc_src_o]
set_false_path -to [get_ports {debug_state_o[*]}]
set_false_path -to [get_ports debug_ebreak_o]

#---------------------------------------------
# Scan read-data bypass: read capture register -> bypass mux -> falling-edge MBIST compare flop
# False in function: the mux selects the macro when scan_mode_i = 0, and each compare flop takes data from
# flops and from the bypass output only. Setup only, because scan capture uses these paths and hold must stay
# checked. The path from the macro to the compare flop stays timed. A scan test clock must be slower than clk_i.
# The guard skips tools without the OpenSTA command get_full_name; they keep the paths timed.
# Doc: tm:ch:dft-architecture
#---------------------------------------------
if { [llength [info commands get_full_name]] } {
    set cvt_hold_nets [get_nets -quiet {*data_dout_r* *tag_dout_r*}]
    set cvt_fail_d    {}
    foreach cvt_net [get_nets -quiet {*g_cmp.fail*_n_q}] {
        foreach cvt_pin [get_pins -quiet -of_objects $cvt_net] {
            if { [get_property $cvt_pin direction] eq "output" } {
                lappend cvt_fail_d [regsub {/Q(_N)?$} [get_full_name $cvt_pin] {/D}]
            }
        }
    }
    puts "cvt bypass exception: [llength $cvt_hold_nets] capture nets, [llength $cvt_fail_d] compare flops"
    if { [llength $cvt_hold_nets] && [llength $cvt_fail_d] } {
        set_false_path -setup -through $cvt_hold_nets -to [get_pins $cvt_fail_d]
    }
}


#---------------------------------------------
# Path Groups — pipeline critical paths
#---------------------------------------------
group_path -name PIPELINE -from [get_clocks clk_i] -to [get_clocks clk_i]


#---------------------------------------------
# Load and Drive Constraints
#---------------------------------------------
# Input drive: sky130_fd_sc_hd__buf_4 models a typical upstream driver strength.
# Without this, OpenROAD STA computes zero input slew which over-optimises
# hold margins and under-estimates input-path delay on setup.
set_driving_cell -lib_cell sky130_fd_sc_hd__buf_4 -pin X [all_inputs]
set_load 0.05 [all_outputs]
set_max_area 0


#---------------------------------------------
# Design Rule Constraints
#---------------------------------------------
set_max_transition  0.5  [current_design]
set_max_capacitance 0.1  [all_outputs]
set_max_fanout      16   [current_design]

#---------------------------------------------
# End of SDC
#---------------------------------------------
