# obs_place.tcl - Fixes the observe flops of each SRAM beside that SRAM
#
# Scope: place_observe.tcl (step CVT.PlaceObserveFlops) sources it and calls cvt_place_observe on the loaded database.
# Contents: cvt_place_observe qrx ?gap_sites?
#   An observe flop is a flop whose Q net name (backslashes removed) matches qrx. Capture group 1 is the instance
#   name of its SRAM without the suffix "_sram". The sram_obs naming gives this: u_x_obs sits beside u_x_sram.
#   Target: the centre of the signal input pins of the SRAM. Clock pins and pins tied to a constant do not count.
#   Each flop goes to the nearest free site and gets the status FIRM, which global and detailed placement keep.
#   The procedure moves no macro, pin, power shape or placed cell. It returns the number of flops.
# The caller sources obs_sites.tcl first. A source command of the flow OpenROAD does not set "info script".
# Call it after the rows are cut and the tap cells are placed, and before global placement.
# Doc: tm:pd:sky130-soc-plugin-librelane-cvt-tcl-scan-insert

proc cvt_plain_name {obj} { return [string map {\\ {}} [$obj getName]] }

proc cvt_box {shape} { return [list [$shape xMin] [$shape yMin] [$shape xMax] [$shape yMax]] }

proc cvt_is_tied {net} {
    foreach it [$net getITerms] {
        if {[$it isOutputSignal] && [string match *__conb_* [[[$it getInst] getMaster] getName]]} { return 1 }
    }
    return 0
}

proc cvt_input_centre {sram} {
    set sx 0
    set sy 0
    set n 0
    foreach it [$sram getITerms] {
        if {![$it isInputSignal] || [string match clk* [[$it getMTerm] getName]]} continue
        set net [$it getNet]
        if {$net eq "NULL" || [cvt_is_tied $net]} continue
        lassign [cvt_box [$it getBBox]] x0 y0 x1 y1
        incr sx [expr {($x0 + $x1) / 2}]
        incr sy [expr {($y0 + $y1) / 2}]
        incr n
    }
    if {$n == 0} { error "[cvt_plain_name $sram] has no connected input pin" }
    return [list [expr {$sx / $n}] [expr {$sy / $n}]]
}

proc cvt_place_observe {qrx {gap_sites 8}} {
    set block [ord::get_db_block]
    set dbu [$block getDbUnitsPerMicron]
    set macros [dict create]
    set groups [dict create]
    set obstacles {}
    foreach inst [$block getInsts] {
        set master [$inst getMaster]
        if {[$master isBlock]} { dict set macros [cvt_plain_name $inst] $inst }
        if {[lsearch -exact {PLACED FIRM LOCKED COVER} [$inst getPlacementStatus]] >= 0} {
            lappend obstacles [cvt_box [$inst getBBox]]
        }
        if {![regexp {__[a-z]*df} [$master getName]]} continue
        set q [$inst findITerm Q]
        if {$q eq "NULL" || [$q getNet] eq "NULL"} continue
        set qname [cvt_plain_name [$q getNet]]
        if {[regexp -- $qrx $qname -> stem]} { dict lappend groups ${stem}_sram [list $qname $inst] }
    }
    foreach blk [$block getBlockages] { lappend obstacles [cvt_box [$blk getBBox]] }

    set rows {}
    foreach row [$block getRows] {
        set site [$row getSite]
        lassign [cvt_box [$row getBBox]] x0 y0 x1 y1
        lappend rows [list $x0 $y0 $x1 [$site getHeight] [$site getWidth] [$row getOrient]]
    }

    set total 0
    foreach sram [lsort [dict keys $groups]] {
        if {![dict exists $macros $sram]} { error "observe flops of $sram: no such macro instance" }
        set flops [lsort -index 0 [dict get $groups $sram]]
        set width 0
        foreach f $flops { set width [expr {max($width, [[[lindex $f 1] getMaster] getWidth])}] }
        lassign [cvt_input_centre [dict get $macros $sram]] tx ty
        set gap [expr {$gap_sites * [lindex $rows 0 4]}]
        set far 0
        foreach f $flops pick [cvt_pick_sites $tx $ty [llength $flops] $width $gap $rows $obstacles] {
            lassign $pick x y orient
            set inst [lindex $f 1]
            $inst setOrient $orient
            $inst setLocation $x $y
            $inst setPlacementStatus FIRM
            lappend obstacles [cvt_box [$inst getBBox]]
            set far [expr {max($far, abs($x + $width / 2 - $tx) + abs($y - $ty))}]
            incr total
        }
        puts [format "CVT-OBS: %s: %d flops, pin centre (%.1f, %.1f) um, farthest flop %.1f um" \
            $sram [llength $flops] [expr {double($tx) / $dbu}] [expr {double($ty) / $dbu}] [expr {double($far) / $dbu}]]
    }
    return $total
}
