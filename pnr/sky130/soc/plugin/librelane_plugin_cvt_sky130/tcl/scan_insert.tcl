# scan_insert.tcl - Netlist-level scan insertion with OpenROAD dft (Sky130 SoC, DFT Stage 2)
#
# Scope: the CVT.ScanInsert step (librelane_plugin_cvt_sky130/__init__.py) runs it. It needs an OpenROAD with set_dft_config,
#   scan_replace and execute_dft_plan (26Q2). The OpenROAD of the Sky130 flow has a different, defective stitcher.
# Contents: reads the flow netlist, replaces flops with scan flops, stitches the chains, and writes the scan netlist and a report.
# Inputs (environment variables):
#   CVT_SCAN_NL_IN, CVT_SCAN_NL_OUT (netlists), CVT_SCAN_TOP (design name), CVT_SCAN_LEFS, CVT_SCAN_LIBS (Tcl lists),
#   CVT_SCAN_REPORT (report file of key=value lines; the step and check_scan_chains.py parse it).
#   CVT_SCAN_CLOCKS: Tcl list of {name port period_ns} triples (the STA clocks the stitcher needs).
#   CVT_SCAN_EXCL_CLKNETS: clock net names whose flops are not scanned (TAP clock, test clock).
#     Inverters and buffers fed only from these nets are followed (negedge-tck flops).
#   CVT_SCAN_EXCL_QRX: regex on the Q net name of flops that are not scanned (crypto key registers).
#   CVT_SCAN_EXPECT_QEXCL: expected count of those flops. -1 skips the check. A mismatch aborts.
#   CVT_SCAN_MAX_LENGTH: set_dft_config -max_length. CVT_SCAN_PORT_ORDER: Tcl list of regexes on the clock net of a chain's first flop. Chains get port indices in this class order.
#   CVT_SCAN_IN_FMT, CVT_SCAN_OUT_FMT: existing top ports in printf style, for example scan_in_i[%d].
#   CVT_SCAN_EN_NET: existing net that every SCE pin joins (soc_top: dft_scan_en, macro: scan_en_i).
#   CVT_SCAN_BUF_CELL: buffer master between the last Q net of a chain and its scan_out port.
#   CVT_SCAN_OUT_GATE_NET (optional): net of the crypto wipe-done signal. When set, CVT_SCAN_OUT_GATE_CELL drives each scan_out port
#     (an AND2: A is the last Q of the chain, B is this net) instead of a buffer.
#     If the net is missing or undriven, the step fails. It never falls back to a buffer.
#   CVT_SCAN_OUT_GATE_CELL: the AND2 master (default sky130_fd_sc_hd__and2_2).
#   CVT_SCAN_REORDER (optional): 1 restitches every chain in the order of scan_order.tcl (same members and lengths).
#   CVT_SCAN_OBSERVE_GROUPS: list of {observe_regex mate_regex} on Q net names; equal captures name one group.
#   CVT_SCAN_EXPECT_CLK_EXCL, CVT_SCAN_JTAG_* (SoC only, off when empty): clock-excluded count and the JTAG flop splice.
# Doc: tm:pd:sky130-soc-plugin-librelane-cvt-tcl-scan-insert

proc env_or {name default} {
    if {[info exists ::env($name)]} { return $::env($name) }
    return $default
}

set top        $::env(CVT_SCAN_TOP)
set nl_in      $::env(CVT_SCAN_NL_IN)
set nl_out     $::env(CVT_SCAN_NL_OUT)
set rpt_file   $::env(CVT_SCAN_REPORT)
set max_len    $::env(CVT_SCAN_MAX_LENGTH)
set in_fmt     $::env(CVT_SCAN_IN_FMT)
set out_fmt    $::env(CVT_SCAN_OUT_FMT)
set en_net_nm  $::env(CVT_SCAN_EN_NET)
set buf_cell   $::env(CVT_SCAN_BUF_CELL)
set gate_net_nm [env_or CVT_SCAN_OUT_GATE_NET {}]
set gate_cell_nm [env_or CVT_SCAN_OUT_GATE_CELL sky130_fd_sc_hd__and2_2]
set excl_nets  [env_or CVT_SCAN_EXCL_CLKNETS {}]
set excl_qrx   [env_or CVT_SCAN_EXCL_QRX {}]
set expect_q   [env_or CVT_SCAN_EXPECT_QEXCL -1]
set port_order [env_or CVT_SCAN_PORT_ORDER {{.*}}]
set reorder    [env_or CVT_SCAN_REORDER 0]
set groups     [env_or CVT_SCAN_OBSERVE_GROUPS {}]
set expect_clk [env_or CVT_SCAN_EXPECT_CLK_EXCL -1]
set jtag_rx    [env_or CVT_SCAN_JTAG_CLKROOT_RX {}]
set jtag_class [env_or CVT_SCAN_JTAG_SPLICE_CLASS {}]
set jtag_port  [env_or CVT_SCAN_JTAG_SEL_PORT {}]
set mux_cell   [env_or CVT_SCAN_JTAG_MUX_CELL sky130_fd_sc_hd__mux2_2]
set se_cell    [env_or CVT_SCAN_JTAG_SE_CELL sky130_fd_sc_hd__and2_2]
set se_fanout  [env_or CVT_SCAN_JTAG_SE_FANOUT 32]
set lg_fanout  [env_or CVT_SCAN_LATCH_GATE_FANOUT 0]
set first_rx   [env_or CVT_SCAN_SHIFT_FIRST_CLKNET_RX {}]
if {$jtag_rx ne ""} {
    if {$jtag_class eq "" || $jtag_port eq ""} {
        puts "CVT-SCAN-ERROR: CVT_SCAN_JTAG_CLKROOT_RX needs CVT_SCAN_JTAG_SPLICE_CLASS and CVT_SCAN_JTAG_SEL_PORT"
        exit 2
    }
    if {$reorder} {
        puts "CVT-SCAN-ERROR: CVT_SCAN_REORDER is not supported with the JTAG splice"
        exit 2
    }
}
if {$reorder} { source [file join [file dirname [info script]] scan_order.tcl] }

foreach f $::env(CVT_SCAN_LEFS) { read_lef $f }
foreach f $::env(CVT_SCAN_LIBS) { read_liberty $f }
read_verilog $nl_in
link_design $top
foreach c $::env(CVT_SCAN_CLOCKS) {
    lassign $c cname cport cper
    create_clock -name $cname -period $cper [get_ports $cport]
}

set db    [ord::get_db]
set block [ord::get_db_block]

set report {}
proc rpt {k v} { lappend ::report "$k=$v" }

proc is_flop {master} { return [regexp {^sky130_fd_sc_hd__(sdf|df)} $master] }
proc is_scan_flop {master} { return [regexp {^sky130_fd_sc_hd__sdf} $master] }
proc pin_net {inst pin} {
    set it [$inst findITerm $pin]
    if {$it eq "NULL"} { return "NULL" }
    return [$it getNet]
}

# 1 when an odd number of inversions lies between the clock source and the clock pin of a flop.
# Any cell other than an inverter, a buffer or a clock gate on that path is an error.
# The result per clock net is cached: one walk per net, not one per flop.
proc clock_is_falling {inst} {
    global net_parity
    set odd 0
    set net [pin_net $inst CLK]
    if {$net eq "NULL"} {
        set net [pin_net $inst CLK_N]
        set odd 1
    }
    set name [$net getName]
    if {![info exists net_parity($name)]} { set net_parity($name) [net_inversions $net $inst] }
    return [expr {$odd ^ $net_parity($name)}]
}

proc net_inversions {net inst} {
    set odd 0
    for {set n 0} {$n < 256} {incr n} {
        set drv ""
        foreach it [$net getITerms] { if {[$it isOutputSignal]} { set drv [$it getInst] } }
        if {$drv eq ""} { return $odd }
        set m [[$drv getMaster] getName]
        set pin A
        if {[regexp {^sky130_fd_sc_hd__(inv|clkinv|clkinvlp|bufinv|clkdlyinv\d*sd\d)_} $m]} {
            set odd [expr {!$odd}]
        } elseif {[regexp {^sky130_fd_sc_hd__s?dlclkp_} $m]} {
            set pin CLK
        } elseif {![regexp {^sky130_fd_sc_hd__(buf|clkbuf|clkdlybuf\w*|dlygate\w*|dlymetal\w*)_} $m]} {
            puts "CVT-SCAN-ERROR: clock of [$inst getName] passes through $m, edge unknown"
            exit 2
        }
        set net [pin_net $drv $pin]
    }
    puts "CVT-SCAN-ERROR: clock loop at [$inst getName]"
    exit 2
}

# {is_jtag falling} of a flop. The clock is walked back through buffers, inverters and clock gates to the first instance
# whose name matches the regex. falling is the inversion parity up to that instance. A walk that ends elsewhere (a port or
# another cell, for example a clock mux of another domain) is not a JTAG flop.
# The walk is cached per clock net: a clock root has thousands of loads, and one walk per flop takes hours.
proc jtag_clock {inst rx} {
    global jtag_net
    set odd 0
    set net [pin_net $inst CLK]
    if {$net eq "NULL"} {
        set net [pin_net $inst CLK_N]
        set odd 1
    }
    if {$net eq "NULL"} { return [list 0 0] }
    set name [$net getName]
    if {![info exists jtag_net($name)]} { set jtag_net($name) [jtag_walk $net $rx] }
    lassign $jtag_net($name) jt parity
    return [list $jt [expr {$jt ? $odd ^ $parity : 0}]]
}

# {is_jtag inversion_parity} of one clock net.
proc jtag_walk {net rx} {
    set odd 0
    for {set n 0} {$n < 256} {incr n} {
        if {$net eq "NULL"} break
        set drv ""
        foreach it [$net getITerms] { if {[$it isOutputSignal]} { set drv [$it getInst] } }
        if {$drv eq ""} break
        if {[regexp $rx [string map {\\ {}} [$drv getName]]]} { return [list 1 $odd] }
        set m [[$drv getMaster] getName]
        set pin A
        if {[regexp {^sky130_fd_sc_hd__(inv|clkinv|clkinvlp|bufinv|clkdlyinv\d*sd\d)_} $m]} {
            set odd [expr {!$odd}]
        } elseif {[regexp {^sky130_fd_sc_hd__s?dlclkp_} $m]} {
            set pin CLK
        } elseif {![regexp {^sky130_fd_sc_hd__(buf|clkbuf|clkdlybuf\w*|dlygate\w*|dlymetal\w*)_} $m]} {
            break
        }
        set net [pin_net $drv $pin]
    }
    return [list 0 0]
}

proc find_master {db name} {
    foreach lib [$db getLibs] {
        set cand [$lib findMaster $name]
        if {$cand ne "NULL"} { return $cand }
    }
    puts "CVT-SCAN-ERROR: no master $name"
    exit 2
}

# The {observe_key mate_key} of a flop from its Q net name. An empty key means "no group".
proc group_keys {qname groups} {
    set keys {{} {}}
    set g 0
    foreach entry $groups {
        # split, not a list read: a list read would consume the backslashes of the expressions
        foreach rx [split $entry " "] side {0 1} {
            set hit [regexp -inline -- $rx [string map {\\ {}} $qname]]
            if {[llength $hit]} { lset keys $side "$g:[join [lrange $hit 1 end] /]" }
        }
        incr g
    }
    return $keys
}

# Rewires the SCD pins of one chain and moves the scan-out port of the tool to the new last flop.
proc restitch_chain {sin sout flops groups} {
    set items {}
    set n_fall 0
    set i 0
    foreach f $flops {
        set falling [clock_is_falling $f]
        incr n_fall $falling
        lassign [group_keys [[pin_net $f Q] getName] $groups] okey mkey
        lappend items [list $i $falling $okey $mkey]
        incr i
    }
    set order {}
    foreach i [cvt_scan_order $items] { lappend order [lindex $flops $i] }
    if {[llength $order] != [llength $flops] || [llength [lsort -unique $order]] != [llength $flops]} {
        puts "CVT-SCAN-ERROR: the new order is not a permutation of the chain"
        exit 2
    }
    set net [$sin getNet]
    foreach f $flops { [$f findITerm SCD] disconnect }
    foreach f $order {
        [$f findITerm SCD] connect $net
        set net [pin_net $f Q]
    }
    $sout disconnect
    $sout connect $net
    return [list $order $n_fall]
}

# Scan shift hold by construction: the flops whose clock tree is late shift first, so the one hop between the two
# trees has a late launch and an early capture. The order inside each group does not change.
proc late_tree_first {sin sout flops rx} {
    set late {}
    set other {}
    foreach f $flops {
        set cn [pin_net $f CLK]
        if {$cn ne "NULL" && [regexp -- $rx [string map {\\ {}} [$cn getName]]]} { lappend late $f } else { lappend other $f }
    }
    if {![llength $late] || ![llength $other]} { return [list $flops [llength $late]] }
    set order [concat $late $other]
    set net [$sin getNet]
    foreach f $flops { [$f findITerm SCD] disconnect }
    foreach f $order {
        [$f findITerm SCD] connect $net
        set net [pin_net $f Q]
    }
    if {$sout ne "NULL"} {
        $sout disconnect
        $sout connect $net
    }
    return [list $order [llength $late]]
}

# ---------------------------------------------------------------- exclusions
array set exclnet {}
foreach n $excl_nets { set exclnet($n) 1 }
# follow single-input inverters / buffers whose input is an excluded clock net
for {set pass 0} {$pass < 4} {incr pass} {
    foreach inst [$block getInsts] {
        set m [[$inst getMaster] getName]
        if {![regexp {^sky130_fd_sc_hd__(inv|clkinv|buf|clkbuf)_} $m]} continue
        set inn [pin_net $inst A]
        if {$inn eq "NULL" || ![info exists exclnet([$inn getName])]} continue
        set outn [pin_net $inst Y]
        if {$outn eq "NULL"} { set outn [pin_net $inst X] }
        if {$outn ne "NULL"} { set exclnet([$outn getName]) 1 }
    }
}
set n_clk_excl 0
set n_q_excl 0
set n_flops 0
foreach inst [$block getInsts] {
    set m [[$inst getMaster] getName]
    if {![is_flop $m]} continue
    incr n_flops
    set cn [pin_net $inst CLK]
    if {$cn eq "NULL"} { set cn [pin_net $inst CLK_N] }
    if {$cn ne "NULL" && [info exists exclnet([$cn getName])]} {
        $inst setDoNotTouch 1
        incr n_clk_excl
        continue
    }
    if {$excl_qrx ne ""} {
        set qn [pin_net $inst Q]
        if {$qn ne "NULL" && [regexp $excl_qrx [$qn getName]]} {
            $inst setDoNotTouch 1
            incr n_q_excl
        }
    }
}
rpt flops_total_before $n_flops
rpt excluded_by_clock $n_clk_excl
rpt excluded_by_qnet $n_q_excl
puts "CVT-SCAN: flops=$n_flops excluded(clock)=$n_clk_excl excluded(qnet)=$n_q_excl"
if {$expect_clk >= 0 && $n_clk_excl != $expect_clk} {
    puts "CVT-SCAN-ERROR: expected $expect_clk clock-excluded flops, found $n_clk_excl (test clock not muxed, or new flops on a raw test clock?)"
    exit 2
}
if {$expect_q >= 0 && $n_q_excl != $expect_q} {
    puts "CVT-SCAN-ERROR: expected $expect_q Q-net-excluded flops, found $n_q_excl (renamed/merged register?)"
    exit 2
}

# ---------------------------------------------------------------- insertion
set_dft_config -max_length $max_len -clock_mixing no_mix
scan_replace
report_dft_plan -verbose
execute_dft_plan

# ---------------------------------------------------------------- chain discovery
set se_bterm [$block findBTerm scan_enable_0]
if {$se_bterm eq "NULL"} { puts "CVT-SCAN-ERROR: tool created no scan_enable_0 (nothing to scan?)"; exit 2 }
set chains {}
set n_late_total 0
set jtag_tool_chains {}
array set is_jtag {}
set k 0
while {[set sin [$block findBTerm scan_in_$k]] ne "NULL"} {
    set sout [$block findBTerm scan_out_$k]
    set net [$sin getNet]
    set first ""
    foreach it [$net getITerms] {
        if {[[$it getMTerm] getName] eq "SCD" && [is_scan_flop [[[$it getInst] getMaster] getName]]} { set first [$it getInst] }
    }
    if {$first eq ""} { puts "CVT-SCAN-ERROR: scan_in_$k reaches no SCD pin"; exit 2 }
    set cur $first
    set flops [list $first]
    set len 1
    array unset seen
    set seen([$cur getName]) 1
    while {1} {
        set q [pin_net $cur Q]
        set nxt ""
        foreach it [$q getITerms] {
            if {[[$it getMTerm] getName] eq "SCD" && [is_scan_flop [[[$it getInst] getMaster] getName]]} { set nxt [$it getInst] }
        }
        if {$nxt eq ""} break
        if {[info exists seen([$nxt getName])]} { puts "CVT-SCAN-ERROR: chain $k loops at [$nxt getName]"; exit 2 }
        set seen([$nxt getName]) 1
        set cur $nxt
        lappend flops $nxt
        incr len
    }
    set lastq [pin_net $cur Q]
    # A chain whose last flop drives a top-level output port gets no scan_out_<k>: the tool uses that port as the
    # chain end. The functional port stays as it is, and the chain's last Q net feeds the scan_out gate below.
    if {$sout eq "NULL"} {
        set n_out 0
        foreach bt [$lastq getBTerms] { if {[$bt getIoType] eq "OUTPUT"} { incr n_out } }
        if {$n_out == 0 || $reorder} {
            puts "CVT-SCAN-ERROR: scan_in_$k without scan_out_$k (chain ends at [$lastq getName])"
            exit 2
        }
        puts "CVT-SCAN: chain $k ends on the functional output [$lastq getName]; the tool made no scan_out_$k"
    } elseif {[$lastq getName] ne [[$sout getNet] getName]} {
        puts "CVT-SCAN-ERROR: chain $k ends at [$lastq getName], scan_out_$k is on [[$sout getNet] getName]"
        exit 2
    }
    if {$jtag_rx ne ""} {
        set n_jtag 0
        foreach f $flops {
            lassign [jtag_clock $f $jtag_rx] jt falling
            if {$jt} {
                set is_jtag([$f getName]) $falling
                incr n_jtag
            }
        }
        if {$n_jtag == $len} {
            lappend jtag_tool_chains [list $k $flops]
            incr k
            continue
        } elseif {$n_jtag != 0} {
            puts "CVT-SCAN-ERROR: chain $k mixes $n_jtag JTAG flops with [expr {$len - $n_jtag}] other flops"
            exit 2
        }
    }
    # a falling-edge flop has CLK_N and no CLK pin
    set cknet [pin_net $first CLK]
    if {$cknet eq "NULL"} { set cknet [pin_net $first CLK_N] }
    set clknet [$cknet getName]
    set cls 999
    set ci 0
    foreach rx $port_order {
        if {[regexp $rx $clknet]} { set cls $ci; break }
        incr ci
    }
    if {$reorder} {
        lassign [restitch_chain $sin $sout $flops $groups] flops n_fall
        set first [lindex $flops 0]
        set cur [lindex $flops end]
        rpt "chain_order.$k" "falling=$n_fall rising=[expr {$len - $n_fall}]"
    }
    if {$first_rx ne ""} {
        lassign [late_tree_first $sin $sout $flops $first_rx] flops n_late
        set first [lindex $flops 0]
        set cur [lindex $flops end]
        incr n_late_total $n_late
        if {$n_late > 0} { rpt "shift_first.$k" $n_late }
    }
    lappend chains [list $cls $k $len $clknet $first $cur]
    incr k
}
if {[llength $chains] == 0} { puts "CVT-SCAN-ERROR: no chains"; exit 2 }
if {$first_rx ne "" && $n_late_total == 0} { puts "CVT-SCAN-ERROR: no scan flop matches CVT_SCAN_SHIFT_FIRST_CLKNET_RX $first_rx"; exit 2 }
set chains [lsort -integer -index 0 [lsort -integer -index 1 $chains]]

# JTAG flops: take them out of the chains of the tool. The falling ones go in front of the splice chain, the rising ones behind it.
set jtag_fall {}
set jtag_rise {}
set splice_idx -1
if {$jtag_rx ne ""} {
    foreach jc $jtag_tool_chains {
        lassign $jc jk jflops
        foreach f $jflops {
            if {$is_jtag([$f getName])} { lappend jtag_fall $f } else { lappend jtag_rise $f }
            [$f findITerm SCD] disconnect
        }
        set jsin [$block findBTerm scan_in_$jk]
        set net [$jsin getNet]
        odb::dbBTerm_destroy $jsin
        if {[llength [$net getITerms]] == 0 && [llength [$net getBTerms]] == 0} { odb::dbNet_destroy $net }
        set sout [$block findBTerm scan_out_$jk]
        if {$sout ne "NULL"} { odb::dbBTerm_destroy $sout }
    }
    if {[llength $jtag_fall] == 0 || [llength $jtag_rise] == 0} {
        puts "CVT-SCAN-ERROR: [llength $jtag_fall] falling and [llength $jtag_rise] rising JTAG flops found (regex $jtag_rx); both must be above 0"
        exit 2
    }
    set ci 0
    set n_splice 0
    foreach ch $chains {
        if {[regexp $jtag_class [lindex $ch 3]]} {
            set splice_idx $ci
            incr n_splice
        }
        incr ci
    }
    if {$n_splice != 1} {
        puts "CVT-SCAN-ERROR: $n_splice chains match CVT_SCAN_JTAG_SPLICE_CLASS $jtag_class, expected 1"
        exit 2
    }
    set sel_bt [$block findBTerm $jtag_port]
    if {$sel_bt eq "NULL" || [$sel_bt getIoType] ne "INPUT"} {
        puts "CVT-SCAN-ERROR: CVT_SCAN_JTAG_SEL_PORT $jtag_port is not an input port"
        exit 2
    }
    set sel_net [$sel_bt getNet]
    set mux_master [find_master $db $mux_cell]
    set se_master [find_master $db $se_cell]
}

# every chain needs a port pair that has no load yet (soc_top: the last pairs belong to the CPU macro)
set n_free 0
while {[set pt [$block findBTerm [format $in_fmt $n_free]]] ne "NULL" && [llength [[$pt getNet] getITerms]] == 0} { incr n_free }
if {[llength $chains] > $n_free} {
    puts "CVT-SCAN-ERROR: [llength $chains] chains but $n_free free scan port pairs (more chains than ports): raise CVT_SCAN_MAX_LENGTH (now $max_len)"
    exit 2
}

# ---------------------------------------------------------------- map tool ports onto the existing soc_top ports
set buf_master "NULL"
foreach lib [$db getLibs] {
    set cand [$lib findMaster $buf_cell]
    if {$cand ne "NULL"} { set buf_master $cand }
}
if {$buf_master eq "NULL"} { puts "CVT-SCAN-ERROR: no master $buf_cell"; exit 2 }

# j41m.17 5(a): scan_out gate.  Resolve the wipe-done net BEFORE touching any port, and fail loudly if it is not there.
set gate_master "NULL"
set gate_net "NULL"
if {$gate_net_nm ne ""} {
    foreach lib [$db getLibs] {
        set cand [$lib findMaster $gate_cell_nm]
        if {$cand ne "NULL"} { set gate_master $cand }
    }
    if {$gate_master eq "NULL"} { puts "CVT-SCAN-ERROR: no master $gate_cell_nm for the scan_out gate"; exit 2 }
    set gate_net [$block findNet $gate_net_nm]
    if {$gate_net eq "NULL"} {
        puts "CVT-SCAN-ERROR: scan_out gate net '$gate_net_nm' not found in the synthesised netlist (optimised away or renamed). Refusing to fall back to a buffer."
        exit 2
    }
    set n_drv 0
    foreach it [$gate_net getITerms] { if {[$it isOutputSignal]} { incr n_drv } }
    foreach bt [$gate_net getBTerms] { if {[$bt getIoType] eq "INPUT"} { incr n_drv } }
    if {$n_drv != 1} {
        puts "CVT-SCAN-ERROR: scan_out gate net '$gate_net_nm' has $n_drv drivers, expected exactly 1"
        exit 2
    }
    set n_gate_loads [llength [$gate_net getITerms]]
    puts "CVT-SCAN: scan_out gate net $gate_net_nm found ($n_gate_loads pins), cell $gate_cell_nm"
    rpt scan_out_gate_net $gate_net_nm
    rpt scan_out_gate_cell $gate_cell_nm
}
set idx 0
foreach ch $chains {
    lassign $ch cls k len clknet first last
    set in_nm  [format $in_fmt $idx]
    set out_nm [format $out_fmt $idx]
    set tin  [$block findBTerm $in_nm]
    set tout [$block findBTerm $out_nm]
    if {$tin eq "NULL" || $tout eq "NULL"} {
        puts "CVT-SCAN-ERROR: chain $k needs ports $in_nm / $out_nm, which do not exist (more chains than ports)"
        exit 2
    }
    # scan in: merge the tool's scan_in_<k> net into the existing port net
    set sin [$block findBTerm scan_in_$k]
    set kin_net [$sin getNet]
    odb::dbBTerm_destroy $sin
    set tgt [$tin getNet]
    if {[llength [$tgt getITerms]] != 0} { puts "CVT-SCAN-ERROR: $in_nm already has loads"; exit 2 }
    $tgt mergeNet $kin_net
    set splice [expr {$idx == $splice_idx}]
    set chain_len $len
    if {$splice} {
        # falling JTAG flops between the port and the head mux
        set net $tgt
        foreach f $jtag_fall {
            [$f findITerm SCD] connect $net
            set net [pin_net $f Q]
        }
        set head_net [odb::dbNet_create $block u_cvt_jtag_head_q]
        set mi [odb::dbInst_create $block $mux_master u_cvt_jtag_bypass_head]
        [$first findITerm SCD] disconnect
        [$mi findITerm A0] connect $tgt
        [$mi findITerm A1] connect $net
        [$mi findITerm S] connect $sel_net
        [$mi findITerm X] connect $head_net
        [$first findITerm SCD] connect $head_net
        set chain_len [expr {$len + [llength $jtag_fall] + [llength $jtag_rise]}]
        if {$chain_len > $max_len} {
            puts "CVT-SCAN-ERROR: chain $idx with the JTAG flops has $chain_len cells, above CVT_SCAN_MAX_LENGTH $max_len"
            exit 2
        }
    }
    # scan out: drop the placeholder tie, put a buffer between the chain's last Q net and the port net
    set sout [$block findBTerm scan_out_$k]
    if {$sout eq "NULL"} {
        set qnet [pin_net $last Q]
    } else {
        set qnet [$sout getNet]
        odb::dbBTerm_destroy $sout
    }
    if {$splice} {
        # rising JTAG flops between the chain and the tail mux
        set chain_q $qnet
        set net $chain_q
        foreach f $jtag_rise {
            [$f findITerm SCD] connect $net
            set net [pin_net $f Q]
        }
        set qnet [odb::dbNet_create $block u_cvt_jtag_tail_q]
        set mo [odb::dbInst_create $block $mux_master u_cvt_jtag_bypass_tail]
        [$mo findITerm A0] connect $chain_q
        [$mo findITerm A1] connect $net
        [$mo findITerm S] connect $sel_net
        [$mo findITerm X] connect $qnet
    }
    set onet [$tout getNet]
    foreach it [$onet getITerms] {
        set im [[[$it getInst] getMaster] getName]
        if {![regexp {^sky130_fd_sc_hd__conb_} $im]} {
            puts "CVT-SCAN-ERROR: $out_nm is driven by $im, expected a conb tie"; exit 2
        }
        odb::dbInst_destroy [$it getInst]
    }
    if {$gate_net ne "NULL"} {
        set gi [odb::dbInst_create $block $gate_master "u_cvt_scan_out_gate_$idx"]
        [$gi findITerm A] connect $qnet
        [$gi findITerm B] connect $gate_net
        [$gi findITerm X] connect $onet
    } else {
        set bi [odb::dbInst_create $block $buf_master "u_cvt_scan_out_buf_$idx"]
        [$bi findITerm A] connect $qnet
        [$bi findITerm X] connect $onet
    }
    rpt "chain.$idx" "tool_id=$k length=$chain_len clock=$clknet first_flop=[$first getName] last_flop=[$last getName] last_q=[$qnet getName]"
    if {$splice} {
        rpt jtag_splice_chain $idx
        rpt jtag_falling [llength $jtag_fall]
        rpt jtag_rising [llength $jtag_rise]
        rpt jtag_splice_chain_length_without_jtag $len
    }
    incr idx
}
rpt chains [llength $chains]
if {$reorder} { rpt reorder 1 }

# scan enable: join every SCE to the existing net
set se_net [$se_bterm getNet]
odb::dbBTerm_destroy $se_bterm
set en_net [$block findNet $en_net_nm]
if {$en_net eq "NULL"} { puts "CVT-SCAN-ERROR: no net $en_net_nm"; exit 2 }
set n_sce 0
foreach it [$se_net getITerms] { incr n_sce }
$en_net mergeNet $se_net
rpt scan_enable_net $en_net_nm
rpt scan_enable_new_sinks $n_sce

# JTAG flops shift only when the select port is 1: their SE is the AND of the scan enable and the port.
# The AND output is constant in the functional timing view, so the resizer never buffers it. Use one AND per
# CVT_SCAN_JTAG_SE_FANOUT flops to bound its load; flops with near names (same block) share a gate.
if {$jtag_rx ne ""} {
    set keyed {}
    foreach f [concat $jtag_fall $jtag_rise] { lappend keyed [list [[pin_net $f Q] getName] $f] }
    set jse_names {}
    set n_moved 0
    foreach pair [lsort -index 0 $keyed] {
        if {$n_moved % $se_fanout == 0} {
            set g [llength $jse_names]
            set jse_net [odb::dbNet_create $block u_cvt_jtag_scan_en_$g]
            set ai [odb::dbInst_create $block $se_master u_cvt_jtag_se_$g]
            [$ai findITerm A] connect $en_net
            [$ai findITerm B] connect $sel_net
            [$ai findITerm X] connect $jse_net
            lappend jse_names [$jse_net getName]
        }
        set it [[lindex $pair 1] findITerm SCE]
        $it disconnect
        $it connect $jse_net
        incr n_moved
    }
    # re-read the netlist: every JTAG flop on the new enable, every other scan flop on the shared one
    set n_jtag_all 0
    foreach inst [$block getInsts] {
        if {![is_scan_flop [[$inst getMaster] getName]]} continue
        lassign [jtag_clock $inst $jtag_rx] jt falling
        incr n_jtag_all $jt
        set have [[pin_net $inst SCE] getName]
        if {$jt ? [lsearch -exact $jse_names $have] < 0 : $have ne [$en_net getName]} {
            puts "CVT-SCAN-ERROR: SE of [$inst getName] is on $have, JTAG flop: $jt"
            exit 2
        }
    }
    if {$n_jtag_all != $n_moved} {
        puts "CVT-SCAN-ERROR: $n_jtag_all JTAG scan flops in the netlist, $n_moved are on the JTAG scan enable"
        exit 2
    }
    rpt jtag_flops $n_moved
    rpt jtag_scan_enable_gates [llength $jse_names]
}

# Lock-up latch gates: one gate cell drives every latch, and no later step buffers a gated clock. Copy the
# gate cell so that each copy drives at most CVT_SCAN_LATCH_GATE_FANOUT latches. The copies share their inputs,
# so clock tree synthesis balances them as sinks of the same tree.
if {$lg_fanout > 0} {
    set by_net [dict create]
    foreach inst [$block getInsts] {
        if {![string match *__dlxtp_* [[$inst getMaster] getName]]} continue
        dict lappend by_net [[pin_net $inst GATE] getName] [list [$inst getName] $inst]
    }
    set n_copies 0
    dict for {net_nm latches} $by_net {
        if {[llength $latches] <= $lg_fanout} continue
        set net [$block findNet $net_nm]
        set drv "NULL"
        foreach it [$net getITerms] { if {[$it isOutputSignal]} { set drv $it } }
        if {$drv eq "NULL"} { puts "CVT-SCAN-ERROR: latch gate net $net_nm has no driver cell"; exit 2 }
        set cell [$drv getInst]
        set i 0
        set copy_net $net
        foreach pair [lsort -dictionary -index 0 $latches] {
            if {$i > 0 && $i % $lg_fanout == 0} {
                set k [incr n_copies]
                set copy [odb::dbInst_create $block [$cell getMaster] u_cvt_latch_gate_$k]
                set copy_net [odb::dbNet_create $block u_cvt_latch_gate_net_$k]
                foreach it [$cell getITerms] {
                    if {[$it isInputSignal]} { [$copy findITerm [[$it getMTerm] getName]] connect [$it getNet] }
                }
                [$copy findITerm [[$drv getMTerm] getName]] connect $copy_net
            }
            set g [[lindex $pair 1] findITerm GATE]
            $g disconnect
            $g connect $copy_net
            incr i
        }
    }
    rpt latch_gate_copies $n_copies
}

# ---------------------------------------------------------------- census after
array set cnt {}
set left_nonscan 0
foreach inst [$block getInsts] {
    set m [[$inst getMaster] getName]
    if {![is_flop $m]} continue
    if {[is_scan_flop $m]} {
        if {![info exists cnt(scan)]} { set cnt(scan) 0 }
        incr cnt(scan)
    } else {
        if {![info exists cnt(nonscan)]} { set cnt(nonscan) 0 }
        incr cnt(nonscan)
    }
}
rpt scan_flops [expr {[info exists cnt(scan)] ? $cnt(scan) : 0}]
rpt nonscan_flops [expr {[info exists cnt(nonscan)] ? $cnt(nonscan) : 0}]

write_verilog $nl_out
set fh [open $rpt_file w]
foreach l $report { puts $fh $l }
close $fh
puts "CVT-SCAN: done, [llength $chains] chains, $n_sce SCE sinks joined to $en_net_nm"
exit 0
