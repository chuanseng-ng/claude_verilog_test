# tools/dft/atpg - DFT Stage 3 ATPG spike (bead j41m.15)

**Current state.** The latest scan netlist shifts cleanly on all 6 fabric chains, through the pins and after TAP entry. 64 random
capture patterns agree with Quaigh. The 99.0 % gate is **not demonstrated**.
Fabric: 97.63 % with the faults that the cut removes (99.69 % without them), below the gate. CPU macro: 99.67 % with unknown SRAM read data and
both capture procedures (`falling_capture.py`, `xgrade.py`), above the gate. With unknown SRAM read data the fabric has 96.25 %.
A replay of 96 flat patterns and 200 faults on the gate netlist agrees with the grade. Open: the fabric gate, and a chain-test pattern set.
Detail: `Doc: tm:ch:dft-architecture`, sections 18.11 to 18.23. The sections below
keep the history of each step. Where they disagree with this paragraph, this paragraph is correct.

Time-boxed open-tool ATPG spike: Quaigh 0.0.6 on a ladder `npu -> crypto -> dma -> fabric`. Findings, tables and caveats:
`Doc: tm:ch:dft-architecture` section 18. Heavy outputs go to `/nobackup/claude_sim_build/j41m15/` (never into git).

Box (user decision 2026-10-28): about 5 working days, 12 GB RAM and 24 h wall per run, stop at the first rung that breaks a limit.
`run_capped.sh` enforces it (`systemd-run --user --scope -p MemoryMax=12G -p MemorySwapMax=0` + `timeout 24h` + `/usr/bin/time -v`)
and writes `metrics.json` (rc, wall, maxrss, cgroup peak, oom_kill, timed_out). Run nothing else heavy meanwhile: systemd-oomd can kill the session.

| File | Role |
|---|---|
| `run_capped.sh`, `run_capped_inner.sh` | capped runner + `metrics.json` |
| `synth_module.sh` | standalone sv2v + Yosys (Sky130 tt Liberty) of one block, for the module rungs |
| `netlist_lib.py` | tiny structural-Verilog reader |
| `derive_hold_mask.py` | the 94 scan-view hold-masked capture flops from STABLE synchroniser Q-net names; `--validate` against the STA's `exempt_pins.txt` |
| `netlist_prep.py` | deletes physical cells; classifies and applies the exclusions (tck / scan_clk / crypto key / hold mask); writes `exclusions.json` |
| `mk_cut.py` | Yosys full-scan cut: Sky130 cells -> logic, scan-mode constants, black boxes, `abc -g`, BLIF with `.latch`, dead-logic drop |
| `unobserve_bbox.py` | drops the black-box (SRAM) input pins from the observation points of a cut; the fault universe stays, so a fault seen only there comes out untestable and `coverage_split.py --baseline-status` counts it |
| `atpg_coverage_report.py` | Quaigh log -> fault / test coverage with the exclusion statement |
| `regrade.py` | independent re-grade of the patterns (own simulator + `quaigh simulate` on fault-injected copies); `--sites` samples only the cell-pin sites |
| `regrade_vl.py` | Verilator + Yosys SAT re-grade of a fault sample (shares nothing with Quaigh); preselected mode for `pin_inject.py` |
| `pin_inject.py` | (j41m.20) injects sampled cell-pin faults at the instance pins of the Verilog netlist, then the generic flow + `regrade_vl.py` |
| `cellpin_report.py` | (j41m.20) cell-pin coverage from a Quaigh `--fault-report`: raw, scan-path pins (SCD/SCE) credited, by pin, whole-cut estimate |
| `untestable_audit.py`, `audit_graph.py` | (j41m.25) sample audit of the SAT-proven untestable cell-pin faults: seeded sample per pin class, cause per fault (tie-off / constant from logic / redundant / cut artifact), independent SAT (python-sat Glucose, not Quaigh), exclusion counterfactual, negative control on detected faults, Wilson extrapolation; `sample` / `analyse` / `report` subcommands |
| `act_only_flops.py` | (j41m.29) flops that Verilator evaluates only in the Active region (they make a scan chain look shorter in the zero-delay replay); `Vreplay +mode=impulse` measures the chain latency |
| `race_free.py` | adds shadow copies of the act-only flops to the replay netlist, so that the zero-delay simulation has no race (TM 18.15, 18.18) |
| `random_patterns.py` | seeded random scan patterns in the Quaigh `.test` format |
| `idle_clocks.py` | holds the clock inputs of a pattern file at 0, the idle value on the tester |
| `site_census.py` | a class for every cell-pin site that the cut drops; `mk_cut.py --cellpin` fails if kept + dropped is not the total. For a prepped netlist, pass the netlists before the exclusions with `--full-netlist` |
| `dropped_audit.py` | SAT verdict for each dropped fault with its capture observed, and with the excluded flops controllable too (needs python-sat) |
| `coverage_split.py` | audited test coverage, fabric and CPU apart, with the dropped faults. The default `--mode scanned` is the rule of record |
| `chain_constraint.py` | cut constraint for falling-edge flops in the CPU scan chains |
| `falling_capture.py` | cut of the falling-edge capture procedure, and the joined status of the two procedures |
| `xgrade.py`, `xgrade.cpp` | 3-valued stuck-at grade of a pattern file with the SRAM read data unknown |
| `run_rung.sh`, `Makefile` | the ladder |

Tools: Yosys 0.46 (the flow's), sv2v 0.0.13.1, Quaigh 0.0.6 (pinned external binary, `tools/dft/build_quaigh.sh`).
`build_quaigh.sh patched` now builds `0.0.6+cvt3`, which includes the three patches. Use it for new runs.
**The fabric needs a patched Quaigh. The first one was `0.0.6+cvt1`** (bead j41m.18, DFT_ARCHITECTURE 18.9): `tools/dft/build_quaigh.sh patched`
applies `quaigh/*.patch` (sparse pattern-detection rows; pattern files byte-identical to stock on timer/npu/crypto/dma,
dma peak 11.42 -> 0.94 GiB) and installs to `/nobackup/claude_sim_build/j41m18/qroot`. Run with
`QUAIGH=/nobackup/claude_sim_build/j41m18/qroot/bin/quaigh W=/nobackup/claude_sim_build/j41m18 make rung-fabric` (5.1 GiB, 50 min). The `dft` devshell in
`flake.nix` provides yosys, sv2v, python; point `QUAIGH=` at the binary.

Quaigh facts relied on (read from its source, DFT_ARCHITECTURE 18.1): `unobservable=N` counts faults whose SAT miter is UNSAT (proven
untestable in the cut); the universe is the collapsed list; `--num-random`/`--num-cycles` switch to random sequential patterns only (no SAT, no
grading), so they are NOT a way to "retry with more random patterns"; a sequential BLIF (`.latch`) is accepted and exposed as full scan.

**Cell-pin fault universe (bead j41m.20, DFT_ARCHITECTURE 18.10).** `mk_cut.py --cellpin` wraps every Liberty cell model so each
port passes through a kept `$_BUF_`, skips `abc`, lowers the primitives to `.names` itself and writes `cut_sites.txt` (the output net
of every pin buffer).  Quaigh `0.0.6+cvt2` (`quaigh/0002-fault-sites.patch`, on top of 0001) grades exactly those faults:
`quaigh atpg|atpg-report --fault-sites cut_sites.txt --fault-report status.txt` (one stuck-at-0/1 pair per pin, no collapsing; the
report gives `k D|U|R|N` per fault).  Without the flags `+cvt2` is byte-identical to `+cvt1` on timer/npu/crypto/dma.  Build:
`PW=<dir> tools/dft/build_quaigh.sh patched` (default `PW` /nobackup/claude_sim_build/j41m20).  The cell-pin cut is checked against
the generic cut by simulation (same outputs on every pattern) and by a formal positional miter (timer).
Fabric result (B3, 944,122 faults): test coverage 99.96 %, fault coverage 88.94 % raw / 94.93 % with SCD/SCE credited, 37 h 57 min,
6.0 GiB peak; the sign-off gate is test coverage only (TM book 18.10 and 2.1).  `cellpin_report.py <cut_dir> status.txt --label L
--out report.json --md` gives the numbers.  A run of more than a few hours must not use the `--scope` of `run_capped.sh` from an
interactive session (the scope ends with the session); start it as a user service:
`systemd-run --user --unit=<name> --collect -p WorkingDirectory=$PWD --setenv=MEM_MAX=12G --setenv=WALL_MAX=72h bash tools/dft/atpg/run_capped.sh <out> -- <cmd>`.

**Bit-packed patterns (`0.0.6+cvt3`, `quaigh/0003-bit-packed-patterns.patch`, on top of 0001 and 0002).** Quaigh stored every pattern as a
`Vec<bool>`, one byte per cut input, and the SAT loop expands each SAT pattern to 64 stored patterns, so the pattern store grew as
`patterns x inputs` bytes.  `+cvt3` stores `ceil(inputs/64)` `u64` words per pattern, packs in `extend_vec` / `add_single_pattern`, and
unpacks only the kept patterns when the pattern file is written.  No behaviour change: the `.test` files are byte-identical to `+cvt2`
(`cmp -s`) on the timer, NPU and crypto cuts and on the DMA cell-pin cut, where the peak RSS drops from 860 MB to 287 MB.  The
`--fault-report` output was not compared.  Build: `PW=<dir> tools/dft/build_quaigh.sh patched` (default `PW`
`/nobackup/claude_sim_build/quaigh_cvt3`).

**Yosys SAT trap (fixed in `regrade_vl.yosys_sat_equiv`, j41m.20).** A net in both `.inputs` and `.outputs` of the comb view (a flop
Q feeding the next flop's D) makes Yosys `miter -equiv` + `sat -prove` report EQUIVALENT for a detectable fault (`y = a & q` vs
`y = 0` with `q` dual, Yosys 0.46).  `dealias_dual_ports` gives such outputs their own net; the regression test is in
`tb/tests/test_dft_atpg_regrade_vl.py`.  Re-grades of the generic cuts made before the fix (j41m.15/.18) were re-run.

Not done here: SVF, SRAM shadowing, delay faults (follow-up beads).  Pattern mapping and the gate-level replay are in the next section.

**Untestable-fault audit (bead j41m.25).** No new ATPG run: it reads the B3 `status.txt`, the `cut5` BLIF and `netlist_cellpin.v`.
`python3 untestable_audit.py sample --cut-dir cut5 --status B3/status.txt --out sample.json` (seed 244, 50 per top-10 pin class plus a
pooled 50 for the rest, and 5 detected faults per class as a negative control), then
`PYTHONPATH=<dir with python-sat> run_capped.sh <out> -- python3 untestable_audit.py analyse --cut-dir cut5 --netlist cut5/netlist_cellpin.v --sample sample.json --out analysis.json`
(about 5 min, under 1 GiB), then `untestable_audit.py report --analysis analysis.json --md`.  `python-sat` is the only extra
dependency (`pip install --target DIR python-sat`).  The cell-level constant analysis reads `assign net = 1'bV;` lines of the prepped
netlist as the cut's exclusion ties; the free-mode counterfactual re-runs each fault with those nets free.  The netlist can hold
one macro module below the top (the flat SoC + CPU netlist): the reader prefixes its cells with the instance name, as Yosys does.

## Falling-edge capture procedure (CPU macro)

The stuck-at rule of record of the CPU macro has two capture procedures (`Doc: tm:ch:dft-architecture`, section 2.1).
A fault is detected if one of them detects it. The second procedure:

1. The clock stops high after the last rising shift edge.
2. `scan_en_i` goes to 0.
3. Only the falling edge is applied. The falling-edge flops capture. The rising-edge flops keep the loaded state.
4. `scan_en_i` goes to 1 while the clock is low. The chains unload.

A falling-edge flop at chain position p holds the loaded bit of position p+1 at this capture. The falling-edge flops
must be at the chain heads; the tool stops with an error if they are not. Only they are observed.
A CPU macro built from the present RTL has no falling-edge flop. The second procedure applies to older macro views only,
and the tool stops with an error on a netlist without such a flop.
Limits: the tester must hold the clock high; the simulation has zero delay; a long clock-high phase of the SRAM
macros is not checked.

Both procedures are graded with `xgrade.py`, which holds the SRAM read data at X. Quaigh has no X, so its `D` is not
enough. `cut.blif` and `cut_sites.txt` come from `mk_cut.py --cellpin`, `map.json` from `pattern_map.py`, and
`cut_pair_nobb.blif` from `chain_constraint.py` and then `unobserve_bbox.py`.

```bash
python3 falling_capture.py cut --cut cut.blif --netlist prep.v --map map.json --out cut_fall.blif
# optional patterns for this procedure: Quaigh ATPG on cut_fall.blif, --fault-sites = sites that are not yet detected
quaigh atpg cut_fall.blif --fault-sites left_sites.txt --fault-report fall_atpg.status -o fall.test
python3 xgrade.py --cut cut_pair_nobb.blif --sites cut_sites.txt --patterns normal.test --out g_normal.status
python3 xgrade.py --cut cut_fall.blif --sites cut_sites.txt --patterns normal.test --out g_fall.status
python3 xgrade.py --cut cut_fall.blif --sites cut_sites.txt --patterns fall.test --out g_fall2.status
python3 falling_capture.py join --atpg normal_atpg.status --normal g_normal.status \
    --falling g_fall.status g_fall2.status --out joined.status
python3 coverage_split.py --status joined.status ...   # the other options as for the normal procedure
```

`join` without `--falling` gives the value of the normal procedure alone. `--atpg` is the status file of the ATPG run of
`normal.test`: a fault without a detection keeps its code, and an ATPG `D` that no grade confirms becomes `N`.
`xgrade.py` needs `g++`. The netlist replay of this procedure is not a tool of the repository.

## Pattern mapping and gate-level scan replay (bead j41m.19)

No module rung (npu, crypto, dma) has a scan netlist: `synth_module.sh` is a plain Yosys synthesis and the cut assumes full scan.  The only
scan-inserted netlist is the fabric post-fill netlist (RUN_2026-10-28_05-14-30, 6 fabric chains), so the replay runs on `soc_top` with the
cell-pin cut (`cut5`, 21,660 patterns of run B3).  Heavy outputs: `/nobackup/claude_sim_build/j41m19/`.

| File | Role |
|---|---|
| `pattern_map.py` | cut `.inputs` / `.latch` Q / `.outputs` / latch D -> (chain, position) or pin or black-box port or fixed value; chain order from the SCD walk through hold buffers; refuses unmapped bits; masks the 94 hold-masked D bits; checks that a clock PI reaches no data endpoint.  Pure helpers: `chain_load_stream`, `chain_unload_stream`.  Pytest: `tb/tests/test_dft_pattern_map.py` |
| `flatten_netlist.py` | puts the CPU macro netlist into the SoC netlist as one module for the replay of a flat cut; each macro name gets the prefix `u_cpu.`, as in the cut |
| `replay_netlist.py` | rewrites the post-fill netlist for simulation: the 3 black boxes and the unscanned free latch become `rp_fv` / `rp_ov` vectors, single stuck-at faults at instance pins get runtime selects `fsel_k` (one build serves all faults), wrapper `replay_top` with `pi_vec` / `po_vec` |
| `replay_vectors.py` | selected patterns + `quaigh simulate --expose-ff` expected response -> `pi/po/ld/ex/mk.hex` and `params_h.h` |
| `replay_main.cpp`, `build_replay.sh` | Verilator 5.048 build of the gate netlist with the PDK functional models (`VL_OPT=-O0` about 36 min, `-Os` about 50 min, 3.8 GiB RSS) and a separate C++ harness (seconds to rebuild): modes `flush`, `pat`, `tapid`; `+tap=0|1`, `+fault=k`, `+npat=N`, `+dump=chain`, `+bypass=0` |
| `fault_sample.py`, `run_replay.py` | seeded fault sample (detected by the first 300 patterns / SAT-proven untestable / SCD / SCE) and the run table |
| `replay_tb.sv` | first, SystemVerilog version of the bench (superseded by the C++ harness: any bench change recompiled the whole netlist) |

Flow: `quaigh simulate --expose-ff cut.blif -i P.test -o E.test`; `pattern_map.py cut.blif sim.v --cut-info cut_info.json --hold-mask --allow-free --out map.json`;
`fault_sample.py`; `replay_netlist.py`; `replay_vectors.py`; `build_replay.sh`; `run_replay.py`.  Quaigh `0.0.6+cvt2` (`j41m20b/qroot`) `atpg-report --fault-report`
gives the per-fault status of a pattern prefix.

Protocol (TM 14.14): scan_mode, three `scan_clk_i` edges with `scan_en=0`, spare edges, then shift; capture = `scan_en=0`, apply PIs, compare POs, one edge,
`scan_en=1`, unload overlapped with the next load.  Pin mode uses the cut's own conditions (scan_mode_i=1, TAP held in reset).

Findings on the **old** netlist `RUN_2026-10-28_05-14-30` (all measured, see the experience record `j41m19-final`):
- the three scan-entry edge-detect flops (`scan_s1_q`, `scan_s2_q`, `scan_prev_q`, chain 3) are scan flops, so `crypto_wipe_done` (and with it `dft_scan_en` and the six `scan_out_o` gates) falls at shift edge 1: no chain shifts;
- the replay therefore holds the wipe-done pins and the async reset gates (80 gate outputs) at 1 during shift phases only (`+bypass=0` turns that off): a what-if, not the shipped design.  With it, chains 0, 1, 2, 4 flush `0011...` exactly; chains 3 and 5 still lose every 1 (cause not found).
- the clock-switch enable latch `_155911_` (`dft_clk_switch.en_b_q`) is the cut's only free pseudo-input; the harness forces it to 1 (its pin-mode value; it reaches no data endpoint).
- TAP entry (`+tap=1`, `+mode=tapid`) is NOT demonstrated: the harness reads IDCODE shifted by one bit and no IR value raised `dft_scan_mode`; the TAP serial path to the chains is a 1-bit stub (STAGE2_CHAIN) anyway, so only the PARALLEL entry exists.

What changed after these findings:
- The crypto scan-entry flops are no longer scan flops, and the SoC was hardened again (`RUN_2026-11-28_02-25-03`). `dft_scan_en` stays high during shift (TM 18.13).
- The flush errors came from a race in the zero-delay replay, not from the netlist. `replay_netlist.py --race-free` removes the race. All 6 chains flush cleanly with the scan bypass off (TM 18.14, 18.15).
- 64 random capture patterns agree with `quaigh simulate` (TM 18.16).
- TAP entry works: the replay reads the correct IDCODE and the flush is clean after TAP entry (TM 18.18).

## Scan chain-test patterns and their proof

| File | Role |
|---|---|
| `chain_test.py` | traces the chains, their lengths and inversions in a flat netlist; writes a per-cycle pattern file (inputs, expected scan-out, masks); makes the `funcgrade/fsim` stimulus; compares the good machine.  `--preset macro` or `soc` selects the pin protocol |
| `chain_excite.py` | proves, from a good-machine evaluation, which scan data and scan enable pin faults of each flop the pattern detects; gives the shift length that each flop needs.  Needs the Liberty file |

Pytest: `tb/tests/test_dft_chain_test.py`.  Manual: `tm:ch:dft-architecture:chain-test`.

The pattern files are large and are not in the repository.  Generate them again from the post-fill netlists
(`$CPU` and `$SOC` are the `*.nl.v` files of the two runs, `$LIB` is the Sky130 HD `tt_025C_1v80` Liberty file):

```bash
python3 netlist_prep.py $CPU cpu_prep.v --exclusions cpu_excl.json --keep-unscanned
python3 netlist_prep.py $SOC soc_prep.v --exclusions soc_excl.json --keep-unscanned
python3 flatten_netlist.py soc_prep.v cpu_prep.v --out soc_flat.v

python3 chain_test.py gen --netlist cpu_prep.v --preset macro --random 3000 --out cpu.chain
python3 chain_test.py gen --netlist soc_flat.v --preset soc --random 3700 --out soc.chain
python3 chain_excite.py --netlist cpu_prep.v --preset macro --pattern cpu.chain --liberty $LIB --out cpu_proof.json
python3 chain_excite.py --netlist soc_flat.v --preset soc --pattern soc.chain --liberty $LIB --out soc_proof.json

python3 chain_test.py stim --pattern soc.chain --good good.stim --grade grade.stim --model m/model.txt
./fsim m/model.txt good.stim ids.txt res 1          # see ../funcgrade/README.md for the model and fsim
python3 chain_test.py check --pattern soc.chain --good-trace res.good
```

The random length must be long enough for the proof: `chain_excite.py` prints `pulses`, the least number of shift
pulses that keeps every proof, and the header of the pattern file gives the number that it has.  After a netlist
change, do the proof again.  The tester protocol is in the manual section.  The pattern file has no TAP scan variant.
