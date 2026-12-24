# place_observe.tcl - Script of the step CVT.PlaceObserveFlops
#
# Scope: LibreLane runs it between the DEF template and global placement when CVT_OBS_PLACE is true.
# Inputs: CVT_PROJ_TCL (this directory), CVT_OBS_PLACE_REGEX (see obs_place.tcl). A run that finds no observe
#   flop fails.
# Doc: tm:pd:sky130-soc-plugin-librelane-cvt-tcl-scan-insert

source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb

source [file join $::env(CVT_PROJ_TCL) obs_sites.tcl]
source [file join $::env(CVT_PROJ_TCL) obs_place.tcl]
set n [cvt_place_observe $::env(CVT_OBS_PLACE_REGEX)]
if {$n == 0} {
    puts stderr "CVT-OBS-ERROR: CVT_OBS_PLACE is set but no flop matches '$::env(CVT_OBS_PLACE_REGEX)'"
    exit 1
}
puts "CVT-OBS: fixed $n observe flops"

write_views
