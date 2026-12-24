# obs_sites.tcl - Nearest free standard-cell sites to a target point
#
# Scope: obs_place.tcl sources it. It is plain Tcl with no OpenROAD command, so tclsh can test it.
# Contents: cvt_pick_sites returns n places {x y orient} for a cell of the given width, each the nearest free
#   one to the target. All values are integers in one unit (database units).
#   rows: {x0 y0 x1 height site_width orient} of each row segment. All rows have one height and lie on one grid.
#   obstacles: {x0 y0 x1 y1} of each placed object.
#   A chosen place keeps the gap to every obstacle in x. Two chosen places keep the gap in x or one free row in y.
# Doc: tm:pd:sky130-soc-plugin-librelane-cvt-tcl-scan-insert

# The nearest x in [x0, x1-width] on the site grid whose cell misses every sorted blocked interval, or "".
proc cvt_free_x {want x0 x1 width site blocked} {
    set best ""
    set start $x0
    foreach iv [concat $blocked [list [list $x1 $x1]]] {
        lassign $iv a b
        set lo [expr {$x0 + (($start - $x0 + $site - 1) / $site) * $site}]
        set hi [expr {min($a, $x1) - $width}]
        if {$hi >= $lo} {
            set hi [expr {$x0 + (($hi - $x0) / $site) * $site}]
            if {$hi >= $lo} {
                set x [expr {$x0 + (($want - $x0 + $site / 2) / $site) * $site}]
                set x [expr {max($lo, min($hi, $x))}]
                if {$best eq "" || abs($x - $want) < abs($best - $want)} { set best $x }
            }
        }
        if {$b > $start} { set start $b }
    }
    return $best
}

proc cvt_pick_sites {tx ty n width gap rows obstacles} {
    set height [lindex $rows 0 3]
    set ymin [lindex $rows 0 1]
    foreach r $rows { set ymin [expr {min($ymin, [lindex $r 1])}] }
    foreach r $rows {
        if {[lindex $r 3] != $height || ([lindex $r 1] - $ymin) % $height} {
            error "rows are not on one grid"
        }
    }
    set blocked [dict create]
    foreach o $obstacles {
        lassign $o ox0 oy0 ox1 oy1
        set k [expr {($oy0 - $ymin) / $height}]
        for {set y [expr {$ymin + $k * $height}]} {$y < $oy1} {incr y $height} {
            dict lappend blocked $y [list [expr {$ox0 - $gap}] [expr {$ox1 + $gap}]]
        }
    }
    set order {}
    foreach r $rows { lappend order [list [expr {abs([lindex $r 1] + $height / 2 - $ty)}] $r] }
    set order [lsort -integer -index 0 $order]
    set want [expr {$tx - $width / 2}]
    set picks {}
    for {set p 0} {$p < $n} {incr p} {
        set best ""
        foreach entry $order {
            lassign $entry dy row
            if {$best ne "" && $dy >= $best} break
            lassign $row x0 y0 x1 h site orient
            set iv [expr {[dict exists $blocked $y0] ? [lsort -integer -index 0 [dict get $blocked $y0]] : {}}]
            set x [cvt_free_x $want $x0 $x1 $width $site $iv]
            if {$x eq ""} continue
            set cost [expr {abs($x - $want) + $dy}]
            if {$best eq "" || $cost < $best} {
                set best $cost
                set pick [list $x $y0 $orient]
            }
        }
        if {$best eq ""} { error "no free site near $tx $ty" }
        lassign $pick x y
        foreach dy [list [expr {-$height}] 0 $height] {
            dict lappend blocked [expr {$y + $dy}] [list [expr {$x - $gap}] [expr {$x + $width + $gap}]]
        }
        lappend picks $pick
    }
    return $picks
}
