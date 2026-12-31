# sky130_soc_scan_view.sdc - Pin-scan constraints that follow sky130_soc.sdc in the scan view.
#
# Scope: tools/dft/make_scan_analysis_sdc.py --scan-mode appends this text. CVT.ScanHold* and tools/dft/scan_view_sta.py
#   use the result. The functional flow does not read it.
# Contents: the timed scan_en_i pin, the static sources of the scan enable, the TDO outputs.
# Inputs: clock scan_clk, which the script creates before this text. scan_en_delay_ns (set below).
# User rules: do not read this file alone. Each block stops the run when it binds nothing.
# Doc: tm:pd:sky130-soc-scan-view-sdc

# Time from a rising edge of scan_clk_i to the change of scan_en_i, both at the pins.
set scan_en_delay_ns 0.0

# scan_en_i is checked edge to edge: the next edge of either polarity captures it.
# The tester holds it around each capture edge, so the pin has no hold check.
set _se_port [get_ports -quiet scan_en_i]
if {[llength $_se_port] != 1} { error "SCAN-VIEW: port scan_en_i not found" }
set _se_ends 0
foreach _e [get_fanout -from $_se_port -endpoints_only -flat] {
    if {![catch {get_property $_e lib_pin_name} _lp] && $_lp eq "SCE"} { incr _se_ends }
}
if {$_se_ends == 0} { error "SCAN-VIEW: scan_en_i reaches no SCE pin" }
set_input_delay $scan_en_delay_ns -clock scan_clk $_se_port
set_false_path -hold -from $_se_port
puts "INFO: SCAN-VIEW: scan_en_i timed to $_se_ends SCE pins"

# The three edge-detect flops of the crypto scan wipe are on no chain and hold 1 during shift and capture.
# Their only change that reaches a scan enable is at scan entry, and the tester protocol covers it.
foreach _net {u_crypto.scan_s1_q u_crypto.scan_s2_q u_crypto.scan_prev_q} {
    set _q [get_pins -quiet -of_objects [get_nets -quiet $_net] -filter {direction == output}]
    if {[llength $_q] != 1} { error "SCAN-VIEW: net $_net: [llength $_q] driver pins, expected 1" }
    set _sce {}
    foreach _e [get_fanout -from $_q -endpoints_only -flat] {
        if {![catch {get_property $_e lib_pin_name} _lp] && $_lp eq "SCE"} { lappend _sce $_e }
    }
    if {[llength $_sce] == 0} { error "SCAN-VIEW: net $_net reaches no SCE pin" }
    set_false_path -from [get_cells -of_objects $_q] -to $_sce
    puts "INFO: SCAN-VIEW: static source $_net: [llength $_sce] SCE pins exempt"
}

# The output delay of tdo_o and tdo_oe_o is a TCK budget, checked in the functional view. Pin scan does not
# strobe these pins against TCK, so the launch from scan_clk has no check here.
set _tdo [get_ports -quiet {tdo_o tdo_oe_o}]
if {[llength $_tdo] != 2} { error "SCAN-VIEW: ports tdo_o and tdo_oe_o not found" }
set _scan_regs [dict create]
foreach _c [all_registers -clock [get_clocks scan_clk] -cells] { dict set _scan_regs [get_full_name $_c] 1 }
set _tdo_src 0
foreach _c [get_fanin -to $_tdo -startpoints_only -flat -only_cells] {
    if {[dict exists $_scan_regs [get_full_name $_c]]} { incr _tdo_src }
}
if {$_tdo_src == 0} { error "SCAN-VIEW: no scan_clk register reaches tdo_o or tdo_oe_o" }
set_false_path -from [get_clocks scan_clk] -to $_tdo
puts "INFO: SCAN-VIEW: TDO outputs exempt from the scan_clk launch ($_tdo_src launch flops)"
