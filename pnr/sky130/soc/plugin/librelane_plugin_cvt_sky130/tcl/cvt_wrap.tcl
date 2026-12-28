# cvt_wrap.tcl - Run a stock LibreLane OpenROAD script with the project's wire-RC calibration
#
# Scope: a CVT plugin step runs it in place of the stock script. CVT_REAL_SCRIPT is the stock script. CVT_PROJ_TCL is this directory.
# Contents: renames Tcl source so that cvt_apply_rc_calibration runs right after every .../common/set_rc.tcl,
#   whichever step script sources it and wherever it does so. The shared LibreLane install is not edited.
# Inputs: _TCL_ENV_IN, CVT_REAL_SCRIPT, CVT_PROJ_TCL and CVT_RC_CALIBRATION. TclStep moves every non-allowlisted variable
#   into the file named by _TCL_ENV_IN, not into the process environment. So the CVT_* variables exist only after this file sources it.
#   io.tcl sources that file again later. That is idempotent.
# User rules: with CVT_RC_CALIBRATION empty, this file only forwards to the real script.
# Doc: tm:pd:sky130-soc-plugin-librelane-cvt-tcl-wrap
source $::env(_TCL_ENV_IN)
source $::env(CVT_PROJ_TCL)/rc_calibration.tcl

# The sign-off SDC holds the DFT ports constant, so repair_design skips every net behind them. A second pass
# without that case analysis bounds their slew and capacitance. The first pass stays as it was, and the case
# analysis is set again before the step writes its views.
if { [info exists ::env(CVT_RSZ_CASE_FREE_PORTS)] && $::env(CVT_RSZ_CASE_FREE_PORTS) ne "" } {
    rename repair_design ::cvt_orig_repair_design
    proc repair_design {args} {
        uplevel 1 [list ::cvt_orig_repair_design {*}$args]
        set ports {}
        foreach {port value} $::env(CVT_RSZ_CASE_FREE_PORTS) { lappend ports $port }
        puts "\[INFO\] cvt: second repair_design pass without case analysis on $ports"
        unset_case_analysis [get_ports $ports]
        uplevel 1 [list ::cvt_orig_repair_design {*}$args]
        foreach {port value} $::env(CVT_RSZ_CASE_FREE_PORTS) { set_case_analysis $value [get_ports $port] }
    }
}

# Scan-view hold pass (CVT.ScanHold*): the step loaded the scan view constraints, so only hold repair may run.
# Primary inputs are held by the tester through capture, so hold from a port is not a real path.
if { [info exists ::env(CVT_SCAN_HOLD_PASS)] && $::env(CVT_SCAN_HOLD_PASS) eq "1" } {
    set ::cvt_port_hold_cut 0
    rename repair_timing ::cvt_orig_repair_timing
    proc repair_timing {args} {
        if { [lsearch -exact $args -setup] >= 0 && [lsearch -exact $args -hold] < 0 } {
            puts "\[INFO\] cvt: scan view hold pass, setup repair skipped"
            return
        }
        if { !$::cvt_port_hold_cut } {
            set_false_path -hold -from [all_inputs -no_clocks]
            set ::cvt_port_hold_cut 1
        }
        uplevel 1 [list ::cvt_orig_repair_timing {*}$args]
    }
}

if { [info exists ::env(CVT_RC_CALIBRATION)] && $::env(CVT_RC_CALIBRATION) ne "" } {
    rename source ::cvt_orig_source
    proc source {args} {
        set rc [uplevel 1 [list ::cvt_orig_source {*}$args]]
        if { [string match "*/common/set_rc.tcl" [lindex $args end]] } {
            cvt_apply_rc_calibration
        }
        return $rc
    }
    puts "\[INFO\] cvt: RC calibration armed: $::env(CVT_RC_CALIBRATION)"
    ::cvt_orig_source $::env(CVT_REAL_SCRIPT)
} else {
    puts "\[INFO\] cvt: RC calibration disabled; running stock script"
    source $::env(CVT_REAL_SCRIPT)
}
