# scan_order.tcl - The order of the flops in one scan chain when CVT_SCAN_REORDER is on
#
# Scope: scan_insert.tcl sources it. It is plain Tcl with no OpenROAD command, so tclsh can test it.
# Contents: cvt_scan_order takes the flops of one chain in the order of the tool. Each item is
#   {id falling observe_key mate_key}. It returns the ids:
#     1. the falling-edge flops, then the rising-edge flops. A rising-edge flop before a falling-edge one
#        would hold the same bit as it after each shift cycle.
#     2. inside each half, the observe flops of one key are adjacent. The group follows the last mate flop of
#        the same key, or stays at its first flop when the half holds no mate.
#     3. all other flops keep the order of the tool.
# Doc: tm:pd:sky130-soc-plugin-librelane-cvt-tcl-scan-insert

proc cvt_scan_group {items} {
    set blocks [dict create]
    set anchor [dict create]
    set i 0
    foreach item $items {
        lassign $item id falling okey mkey
        if {$okey ne ""} {
            dict lappend blocks $okey $id
        }
        if {$mkey ne ""} { dict set anchor $mkey $i }
        incr i
    }
    set out {}
    set done [dict create]
    set i 0
    foreach item $items {
        lassign $item id falling okey mkey
        if {$okey eq ""} {
            lappend out $id
        } elseif {![dict exists $anchor $okey] && ![dict exists $done $okey]} {
            lappend out {*}[dict get $blocks $okey]
            dict set done $okey 1
        }
        if {$mkey ne "" && [dict get $anchor $mkey] == $i && [dict exists $blocks $mkey]} {
            lappend out {*}[dict get $blocks $mkey]
        }
        incr i
    }
    return $out
}

proc cvt_scan_order {items} {
    set falling {}
    set rising {}
    foreach item $items {
        if {[lindex $item 1]} {
            lappend falling $item
        } else {
            lappend rising $item
        }
    }
    return [concat [cvt_scan_group $falling] [cvt_scan_group $rising]]
}
