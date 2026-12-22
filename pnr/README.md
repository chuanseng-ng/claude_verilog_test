# Physical Design (Place & Route) Directory

This directory contains the physical design flows. The live flows use LibreLane. An older flow of OpenROAD scripts remains.

## Directory Structure

```text
pnr/
├── sky130/              # Sky130 CPU macro and SoC: the only node with real DRC and LVS
├── asap7/               # ASAP7 CPU, GPU and SoC (predictive)
├── freepdk45/           # FreePDK45 flow (predictive, dormant)
├── commercial/          # Commercial flow comparison (indicative)
├── constraints/         # SDC and UPF files, UPF facts
├── plugins/             # Project LibreLane plugins: synthesis gate, scan insertion
├── librelane_patches/   # Patches for the external LibreLane install
├── scripts/, config/    # OpenROAD script flow and timing helper scripts
├── librelane/, openlane1/  # Old flows, kept as a fallback
└── Makefile             # All targets
```

## Flow Overview

The physical design flow consists of these stages:

1. **Synthesis** (RTL → netlist)
2. **Floorplan** (die size, I/O placement, power grid)
3. **Placement** (cell placement)
4. **CTS** (clock tree synthesis)
5. **Routing** (wire generation)
6. **Parasitic Extraction** (RC extraction)
7. **STA** (static timing analysis)
8. **Power Analysis** (dynamic + leakage power)
9. **Physical Verification** (DRC/LVS)
10. **Gate-Level Simulation** (functional + timing verification)

## Usage

See `Doc: tm:pd:openroad-flow` for complete flow documentation.

### Quick Start

```bash
# LibreLane flows, from the repository root
make -C pnr help
make -C pnr librelane-sky130-cpu
make -C pnr librelane-sky130-soc
```

The OpenROAD script flow, from this directory:

```bash
# Run full flow
make all

# Run individual stages
make synth
make place
make route
make sta

# Generate reports
make report_timing
make report_power
make report_area

# Clean all artifacts
make clean
```

## Directory status (which flow is live)

| Directory | Status |
| :-------- | :----- |
| `asap7/cpu/`, `asap7/gpu/`, `asap7/soc/` | **LIVE** — the ASAP7 flows (`librelane-asap7`, `-gpu`, `-soc`, `-soc-multiclock`) |
| `asap7/template/` | Copy-me starting point for a new ASAP7 design; no target of its own. Its `check_source_closure.py` "gap" is a placeholder-path artifact, not a defect |
| `sky130/cpu/`, `sky130/soc/` | **LIVE** — the only flows with real Magic DRC + Netgen LVS (`librelane-sky130-cpu`, `librelane-sky130-soc`, GH #102/#103/#104). The SoC target runs the RC-calibrated `config_rccal.json` by default (bead `e45j`, Doc: cr:defect:sky130-slew-cap-e45j:7-adoption-2026-10-09-rccal-is-the-default-max-cap-gated-with-a-named-waiver); `sky130-cpu-sv2v` (auto-run by `librelane-sky130-cpu`) flattens the CPU cone with sv2v, since the Synlig frontend mis-elaborated the hazard-unit selects (bead `dud4`); `librelane-sky130-soc-norccal` runs the old `config.json`; `sky130-soc-maxcap-check` re-runs the named max-cap waiver check on a finished run |
| `freepdk45/` | **DORMANT but intentional** — no per-node replacement exists; `librelane-nangate45` is the only path to that node |
| `librelane/` | **SUPERSEDED** by `sky130/cpu/`, which was forked from it with DRC/LVS enabled (`Doc: tm:pd:sky130-real-drc-lvs` §Stage 1). Last run 2026-03-25; `librelane-sky130` kept as a fallback |
| `openlane1/` | **SUPERSEDED** by `sky130/cpu/`. Docker/OL1 path (`docker-run`, `docker-synth`, `docker-results`) kept as a fallback; last run 2026-03-15 |

Both superseded directories carry the stale `VERILOG_FILES` package-closure gap tracked in bead
`135` — run `python3 tools/verif/check_source_closure.py <config.json>` before trusting either.
`openlane/` (speculative OpenLane-2 scaffolding, never wired to any Makefile target) was deleted;
LibreLane is the OL2-lineage tool this project uses.

> **Two flows coexist here.** The *Usage* / *Quick Start* section above drives the standalone
> Yosys + OpenROAD + OpenSTA script flow (`pnr/scripts/0*.tcl`, reading `pnr/config/` and
> `pnr/constraints/`) — those targets are real and still work. The per-node directories in the
> table above are the LibreLane flows, invoked through the `librelane-*` targets instead. Run
> `make -C pnr help` for the authoritative target list.

## Current results

| Design | State |
| :----- | :---- |
| Sky130 SoC | `RUN_2026-11-28_02-25-03`: hold, LVS and routing DRC are clean. **Setup fails** at max_ss (−0.376 ns) and nom_ss (−0.125 ns) at 40 MHz. |
| Sky130 CPU macro | Meets 75 MHz at the typical and fast corners. The slow corners fail. |
| ASAP7 CPU, GPU, SoC | **Unvalidated.** The macro views come from a frontend that produced wrong logic, and the power grid was empty. |
| FreePDK45 | Dormant |

"Nine corners" on Sky130 means nine labels on one SRAM model. Read `Doc: tm:ch:standing-caveats` before you quote a figure.
The run histories are in `Doc: tm:pd:sky130-real-drc-lvs`, `Doc: cr:run:asap7-cpu` and `Doc: cr:run:asap7-gpu`.

## Hard-Macro Views (Phase-5 SoC hand-off)

Export an ASAP7 block as LEF + LIB + netlist for hierarchical SoC P&R:

```bash
make macro-views-asap7 BLOCK=gpu     # latest GPU run → asap7/gpu/macro/
make macro-views-asap7               # latest CPU run → asap7/cpu/macro/ (BLOCK=cpu default)
```

The flat post-route netlist is committed gzipped (`<design>.nl.v.gz`; the raw GPU netlist is
~103 MB, over GitHub's 100 MB limit). Run `gunzip -k <design>.nl.v.gz` to restore it. The LEF
(gitignored, regenerated on demand) and LIB are read directly by P&R tools.

## Synthesis undef gate and Surelog cache (bead gc0y)

Every `librelane-*` target in `Makefile` carries `$(SYNTH_GATE_ENV)`, which puts `pnr/plugins` on
`PYTHONPATH`. The plugin `librelane_plugin_cvt_synthgate` (a) runs `tools/verif/check_synth_undef.py`
after `Yosys.JsonHeader`/`Yosys.Synthesis` and aborts the flow on frontend undef substitution, and
(b) runs every Pyosys step with its **own step directory as cwd**. Surelog writes its `slpp_all/`
cache to the cwd, and the targets run LibreLane from the shared `LIBRELANE_DIR` checkout, so before
this the cache was shared by every project and worktree (measured stale-source hazard, bead dud4).
Reports: `<run>/*yosys*/synth_undef_gate.rpt` (includes the per-function count of exempted sv2v function
temporaries, bead j1b7; the SoC flows run the gate blocking, no warn mode needed). `CVT_SYNTH_GATE=warn|off`
is an escape hatch for experiments only. Direct `python3 -m librelane` runs outside the Makefile must add
`PYTHONPATH=<repo>/pnr/plugins` and a private cwd themselves. See `Doc: tm:flow:synth-undef-gate`.

## Quality Gates

These are the targets of a sign-off run. No present design meets all of them. See "Current results".

- Setup and hold: no violation at any corner
- Routing DRC: 0, and the router committed wires
- LVS: 0 errors
- Magic and KLayout DRC: 0 after the recorded waivers
- Netlist simulation: agrees with the RTL
- CDC timing check: passes at each corner

## Target Technologies

- **Sky130**: 130 nm open-source PDK (main target)
- **ASAP7**: 7 nm predictive PDK
- **FreePDK45**: 45 nm predictive PDK (dormant)

## Tools Required

- LibreLane (external install, `LIBRELANE_DIR`)
- sv2v and Yosys (synthesis)
- OpenROAD (place and route) and OpenSTA (timing)
- Magic, KLayout and Netgen (Sky130 DRC and LVS)
- Verilator (netlist simulation)

## References

- OpenROAD Flow Spec: `Doc: tm:pd:openroad-flow`
- UPF Power Spec: `Doc: ds:ch:upf-power-spec`
- SDC Timing Constraints: `constraints/*.sdc`
