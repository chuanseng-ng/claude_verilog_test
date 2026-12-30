# capture_place.tcl - Fixes the read capture cells of each SRAM in the rows beside its data pins
#
# Scope: step CVT.PlaceReadCapture, between the DEF template and global placement (CVT_CAPTURE_PLACE true).
# Contents: the cells of a read bit are the flops whose Q net name matches CVT_CAPTURE_QNET_REGEX and whose D pin
#   is reached from a dout pin of the SRAM through at most CVT_CAPTURE_DEPTH combinational cells, and those cells.
#   Each cell goes to the nearest free site outside the macro edge that holds the pin of its bit (on the 4 KB macro
#   dout0 is on the bottom edge and dout1 is on the top edge). It is FIRM during global placement;
#   release_capture.tcl then makes it movable, so detailed placement and the resizer can size and legalize it.
#   The SRAM launches read data on the falling edge, so the path to these flops has half a period.
# Inputs: CVT_PROJ_TCL, CVT_CAPTURE_QNET_REGEX, CVT_CAPTURE_DEPTH. A macro with a dout pin and no capture flop fails
#   the step.
# Doc: tm:pd:sky130-sram-timing-views

source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb

source [file join $::env(CVT_PROJ_TCL) obs_sites.tcl]
source [file join $::env(CVT_PROJ_TCL) obs_place.tcl]

# Walk the loads of net. found gets {inst-name {level inst}} for every cell on a way to a capture flop.
proc cvt_walk {net depth level qrx found} {
    upvar 1 $found f
    set hit 0
    foreach it [$net getITerms] {
        if {![$it isInputSignal]} continue
        set inst [$it getInst]
        set master [$inst getMaster]
        if {[$master isBlock]} continue
        set mname [$master getName]
        if {[regexp {__[a-z]*df} $mname]} {
            if {[[$it getMTerm] getName] ne "D"} continue
            set q [$inst findITerm Q]
            if {$q eq "NULL" || [$q getNet] eq "NULL"} continue
            if {![regexp -- $qrx [cvt_plain_name [$q getNet]]]} continue
            dict set f [$inst getName] [list 99 $inst]
            set hit 1
            continue
        }
        if {$depth <= 0 || [string match *diode* $mname]} continue
        foreach out [$inst getITerms] {
            if {![$out isOutputSignal] || [$out getNet] eq "NULL"} continue
            if {[cvt_walk [$out getNet] [expr {$depth - 1}] [expr {$level + 1}] $qrx f]} {
                dict set f [$inst getName] [list $level $inst]
                set hit 1
            }
        }
    }
    return $hit
}

# The band of height depth outside the macro edge that holds a pin at height py: {y_lo y_hi y_target}. A pin above
# the middle of the macro is on its top edge.
proc cvt_band {py my0 my1 depth target} {
    if {2 * $py > $my0 + $my1} { return [list $my1 [expr {$my1 + $depth}] [expr {$my1 + $target}]] }
    return [list [expr {$my0 - $depth}] $my0 [expr {$my0 - $target}]]
}

# The row parts in the band y_lo..y_hi, cut to the macro width plus margin, on the site grid.
proc cvt_rows_band {rows mx0 y_lo y_hi mx1 margin} {
    set near {}
    foreach r $rows {
        lassign $r x0 y0 x1 h site orient
        if {$y0 < $y_lo || $y0 + $h > $y_hi} continue
        set lo [expr {max($x0, $mx0 - $margin)}]
        set lo [expr {$x0 + (($lo - $x0 + $site - 1) / $site) * $site}]
        set hi [expr {min($x1, $mx1 + $margin)}]
        if {$hi - $lo < $site} continue
        lappend near [list $lo $y0 $hi $h $site $orient]
    }
    return $near
}

proc cvt_place_capture {qrx depth {gap_sites 8}} {
    set block [ord::get_db_block]
    set dbu [$block getDbUnitsPerMicron]
    set obstacles {}
    set srams {}
    foreach inst [$block getInsts] {
        if {[[$inst getMaster] isBlock]} { lappend srams $inst }
        if {[lsearch -exact {PLACED FIRM LOCKED COVER} [$inst getPlacementStatus]] >= 0} {
            lappend obstacles [cvt_box [$inst getBBox]]
        }
    }
    foreach blk [$block getBlockages] { lappend obstacles [cvt_box [$blk getBBox]] }
    set rows {}
    foreach row [$block getRows] {
        set site [$row getSite]
        lassign [cvt_box [$row getBBox]] x0 y0 x1 y1
        lappend rows [list $x0 $y0 $x1 [$site getHeight] [$site getWidth] [$row getOrient]]
    }
    set gap [expr {$gap_sites * [lindex $rows 0 4]}]
    set done [dict create]
    set flops 0
    set cells 0
    foreach sram [lsort -command {apply {{a b} {string compare [$a getName] [$b getName]}}} $srams] {
        set bits {}
        set macro_has_dout 0
        foreach it [$sram getITerms] {
            if {![regexp {^dout\d\[\d+\]$} [[$it getMTerm] getName]] || [$it getNet] eq "NULL"} continue
            set macro_has_dout 1
            set b [$it getBBox]
            lappend bits [list [expr {([$b xMin] + [$b xMax]) / 2}] $it [expr {([$b yMin] + [$b yMax]) / 2}]]
        }
        if {!$macro_has_dout} continue
        lassign [cvt_box [$sram getBBox]] mx0 my0 mx1 my1
        set around {}
        foreach o $obstacles {
            lassign $o ox0 oy0 ox1 oy1
            if {$oy1 > $my0 - 90 * $dbu && $oy0 < $my1 + 90 * $dbu && $ox1 > $mx0 - 40 * $dbu && $ox0 < $mx1 + 40 * $dbu} { lappend around $o }
        }
        set n 0
        set far 0
        foreach bit [lsort -integer -index 0 $bits] {
            lassign $bit px it py
            # the free rows outside the edge that holds this pin, for gates and for flops
            lassign [cvt_band $py $my0 $my1 [expr {80 * $dbu}] [expr {4 * $dbu}]] ylo yhi gate_y
            lassign [cvt_band $py $my0 $my1 [expr {80 * $dbu}] [expr {12 * $dbu}]] ylo yhi flop_y
            set near [cvt_rows_band $rows $mx0 $ylo $yhi $mx1 [expr {20 * $dbu}]]
            if {![llength $near]} { error "no standard cell row at a dout pin of [$sram getName]" }
            set found [dict create]
            cvt_walk [$it getNet] $depth 0 $qrx found
            # gates first (nearest to the pin), flops last
            set list {}
            dict for {name entry} $found {
                if {![dict exists $done $name]} { lappend list $entry; dict set done $name 1 }
            }
            foreach entry [lsort -integer -index 0 $list] {
                lassign $entry level inst
                set width [[$inst getMaster] getWidth]
                set ty [expr {$level == 99 ? $flop_y : $gate_y}]
                lassign [lindex [cvt_pick_sites $px $ty 1 $width $gap $near $around] 0] x y orient
                $inst setOrient $orient
                $inst setLocation $x $y
                $inst setPlacementStatus FIRM
                odb::dbBoolProperty_create $inst CVT_CAPTURE true
                set box [cvt_box [$inst getBBox]]
                lappend obstacles $box
                lappend around $box
                set far [expr {max($far, abs($x + $width / 2 - $px) + abs($y - $py))}]
                incr n
                if {$level == 99} { incr flops }
            }
        }
        if {!$n} { error "no capture flop behind the dout pins of [$sram getName]" }
        incr cells $n
        puts [format "CVT-CAPTURE: %s: %d cells, farthest from its pin %.1f um" \
            [cvt_plain_name $sram] $n [expr {double($far) / $dbu}]]
    }
    puts "CVT-CAPTURE: fixed $cells cells, $flops of them flops"
    return $cells
}

if {[cvt_place_capture $::env(CVT_CAPTURE_QNET_REGEX) $::env(CVT_CAPTURE_DEPTH)] == 0} {
    puts stderr "CVT-CAPTURE-ERROR: CVT_CAPTURE_PLACE is set but no capture cell was found"
    exit 1
}

write_views
