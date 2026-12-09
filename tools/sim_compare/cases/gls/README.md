# A8 GLS: no xezim-only failure to reduce

All three simulators produced identical per-cycle traces on every arm (see docs/verification/XEZIM_A8_GLS.md),
so there is no xezim-only repro. The one behaviour worth keeping as a regression probe is "unconnected input
ports float to Z": run `tools/sim_compare/gls/gls_job.sh <sim> sky130 rtl <out> trivial ma7_branch` with
`NOTIE=1`; xezim, VCS and xrun agree (71 / 60 commits, versus 74 / 196 with the ports tied low).
