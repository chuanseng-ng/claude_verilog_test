# sta_sram_dout_window.tcl - Writes the hold paths that start at an SRAM dout pin, as JSON
#
# Scope: STA_CMDS of pnr/scripts/sta_load_sky130_soc.tcl on a finished run, at each corner.
# Contents: for every endpoint behind a dout pin of a sky130 SRAM macro, the earliest path. tools/verif/
#   check_sram_dout_window.py reads the file and checks the dout validity window, which the Liberty cannot express.
# Inputs: DOUT_JSON (required): output file.
# Doc: tm:pd:sky130-sram-timing-views
set _pins {}
foreach _c [get_cells -filter {ref_name =~ sky130_sram_*} *] {
    foreach _p [get_pins -of_objects $_c] {
        if {[string match */dout* [get_full_name $_p]]} { lappend _pins $_p }
    }
}
if {[llength $_pins] == 0} { puts "ERROR: no SRAM dout pin"; exit 2 }
puts "DOUT-WINDOW: [llength $_pins] dout pins"
report_checks -path_delay min -through $_pins -group_path_count 100000 -endpoint_path_count 1 \
    -digits 4 -format json > $::env(DOUT_JSON)
