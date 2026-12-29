# sky130_cpu_pnr.sdc - PnR constraints of the CPU macro: the sign-off constraints with a hold guard on the inputs
#
# Scope: PNR_SDC_FILE only. SIGNOFF_SDC_FILE stays sky130_cpu.sdc, so the checked target does not change.
# Contents: routed input hold is worse than the resizer estimate, because the clock insertion delay is not known
#   before routing. A lower input minimum delay during PnR makes the resizer add the extra delay.
# Doc: tm:pd:sky130-sram-timing-views

set cvt_hold_guard 0.9
source $::env(DESIGN_DIR)/constraints/sky130_cpu.sdc
