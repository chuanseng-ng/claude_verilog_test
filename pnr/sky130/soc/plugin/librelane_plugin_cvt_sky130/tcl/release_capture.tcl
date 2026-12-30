# release_capture.tcl - Makes the read capture cells movable again after global placement
#
# Scope: step CVT.ReleaseReadCapture, right after global placement (CVT_CAPTURE_PLACE true).
# Contents: each instance that capture_place.tcl marked gets the status PLACED. Its position stays.
#   A run that finds no marked instance fails.
# Doc: tm:pd:sky130-sram-timing-views

source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb

set n 0
foreach inst [[ord::get_db_block] getInsts] {
    if {[odb::dbBoolProperty_find $inst CVT_CAPTURE] eq "NULL"} continue
    $inst setPlacementStatus PLACED
    incr n
}
if {$n == 0} {
    puts stderr "CVT-CAPTURE-ERROR: no marked capture cell to release"
    exit 1
}
puts "CVT-CAPTURE: released $n cells"

write_views
