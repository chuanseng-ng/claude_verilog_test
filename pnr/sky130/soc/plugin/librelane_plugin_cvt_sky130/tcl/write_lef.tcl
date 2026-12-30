# write_lef.tcl - The stock Magic LEF writer, with each macro read from its LEF view instead of its GDS
#
# Scope: step CVT.WriteLEF, a substitute for Magic.WriteLEF.
# Contents: lef.tcl parses the macro GDS. Magic has no layer for the mask add and mask drop shapes of the OpenRAM
#   bit cells and reports each one as a fatal read error. An abstract LEF of the design needs only the macro
#   outline, pins and obstructions, which the macro LEF holds; Magic.DRC and Magic.SpiceExtraction read it too.
#   No message is filtered. The script fails if lef.tcl no longer reads the macros through read_macro_gds.
# Doc: tm:pd:sky130-sram-timing-views

set cvt_magic $::env(SCRIPTS_DIR)/magic
source $cvt_magic/common/read.tcl
set ::cvt_macro_lef_reads 0
proc read_macro_gds {} {
    incr ::cvt_macro_lef_reads
    read_macro_lef
}
# lef.tcl sources read.tcl again, which would bring back the GDS read
rename source ::cvt_source
proc source {path} {
    if {[file tail $path] ne "read.tcl"} { uplevel 1 [list ::cvt_source $path] }
}
::cvt_source $cvt_magic/lef.tcl
rename source {}
rename ::cvt_source source

if {!$::env(MAGIC_LEF_WRITE_USE_GDS) && $::cvt_macro_lef_reads == 0} {
    puts stderr "\[ERROR\] CVT.WriteLEF: lef.tcl did not call read_macro_gds, so no macro LEF was read"
    exit 1
}
