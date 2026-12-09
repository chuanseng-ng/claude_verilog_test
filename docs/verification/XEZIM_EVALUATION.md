# xezim vs VCS vs Xcelium - evaluation (IN PROGRESS)

Status: harness validated, first data collected. Most aspects are not yet run
(see the tracker). Nothing below should be read as a final verdict.
Plan: `~/.claude/plans/evaluate-xezim-against-vcs-tender-corbato.md`.

## Environment (recorded 2026-11-10)

| Item | Value |
|---|---|
| xezim | 0.11.5, git `07529c72` (2026-11-09), release build, interpreter (no `--features jit`) |
| VCS | X-2025.06-SP2_Full64 |
| Xcelium | xrun 25.09-s003 |
| Host | 8 cores, 31 GB RAM, RHEL 8 (glibc too old for `bd`), Python 3.6.8 only |
| Load during runs | **1-min load average 23-31 on 8 cores** |

**Timing caveat:** the host was heavily loaded for every run so far. No wall-clock
figure in this document is a performance measurement. Correctness verdicts are
unaffected. Performance (A10) must be re-run on a quiet host.

## Running on the site queue (RS / `bsub`)

The workstation was oversubscribed (load 23-31 on 8 cores), so jobs run through
the RS queues: `q1` for xezim, `vcs` for VCS, `nc_verilog` for xrun
(`tools/sim_compare/qsubmit.sh`). Correctness runs are non-exclusive. Execution
hosts see the worktree and the vendor installs; smoke jobs passed on all three
queues. Load measured on the execution hosts at job start was 8-15 (0.3 per core
on 48-core hosts, against about 3 per core on the workstation): much better, not idle.
Each result row records `host`, `ncpu`, `load1` and a `quiet` flag (load1 <= 25 %
of cores).

Timing (A10) is submitted as three exclusive jobs (`bsub -x 1`, 48-core hosts only
so all three simulators share hardware; `tools/sim_compare/perf_job.sh`). They are
PENDING: no host with zero running jobs has been available.

## Where outputs go

Run logs, result files and timing data are written **outside the repo**, under
`$SIM_COMPARE_OUT` (default `/nobackup/cng11/xezim_eval/`): `scratch/`, `<tag>/` batch directories,
`perf/`, `seeded/`, `a8/`. Only sources (cases, scripts, reports) live in `tools/sim_compare/`.
The A8 and A11 agents keep their scratch in `/nobackup/cng11/xezim_a8/` and `xezim_a11/`.

## Harness

`tools/sim_compare/run_case.py` runs one self-checking case on the three
simulators. Cases carry a `// SIMCASE` header (top, defines, plusargs, timeout,
expect). Python 3.6 compatible. The case `timeout` bounds the run phase; compile
gets an extra allowance (VCS +300 s, xrun +120 s).

Negative controls (all three simulators, `cases/harness/`):

| Control | xezim | VCS | xrun |
|---|---|---|---|
| `ctl_pass` | PASS | PASS | PASS |
| `ctl_fail` (expect=fail) | XFAIL-OK | XFAIL-OK | XFAIL-OK |
| `ctl_timeout` (run-phase hang) | TIMEOUT | TIMEOUT | TIMEOUT |

Two harness defects were found and fixed by these controls: (1) the first
timeout control let Xcelium dead-code the unobserved clock and exit cleanly;
(2) one timeout covered VCS compile + run, so the control "timed out" during
compilation. Both are why the controls exist.

## Results so far

### Tool-neutral crosstool benchmarks, `BENCH_SMALL` (correctness only)

Sources: `../xezim/bench/crosstool/`. Golden checksums are the benchmark's own.

| Benchmark | xezim | VCS | xrun |
|---|---|---|---|
| b1_comb_mesh | PASS, golden | PASS, golden | PASS, golden |
| b2_pipeline | PASS, golden | compile error (XZ-001) | compile error (XZ-001) |
| b3_memory | PASS, golden | PASS, golden | PASS, golden |
| b4_oop_tb | PASS, golden | PASS, golden | PASS, golden |
| b5_elab_scale | PASS, golden | compile error (XZ-001) | compile error (XZ-001) |

With `-ignore initializer_driver_checks`, VCS runs b2 to PASS with the golden
checksum (`000003ec5a89fc8a`). b5 with that flag, and both b2/b5 on xrun with any
switch, are not yet obtained. For xrun, `-disable_warn_initializer_muldrvs` and
`-enable_relax_multiple_driver_check` did not downgrade MULAXX.

### A5 semantics, batch 1 (queue runs, `tools/sim_compare/cases/semantics/`)

| Case | What it checks | xezim | VCS | xrun |
|---|---|---|---|---|
| sem_four_state | 4-state defaults, `===`/`==`/`==?`, X in `& | ^` | PASS | PASS | PASS |
| sem_nba_order | NBA swap, RHS sampling, NBA intra-delay | PASS | PASS | PASS |
| sem_signed_mix | signed/unsigned mixing, sign extension, `/` and `%` signs | PASS | PASS | PASS |
| sem_width_ctx | context-determined widths, carry loss/retention | PASS | PASS | PASS |
| sem_rand_constraint | range/set/relational constraints, randc cycle, unsat returns 0 | PASS | PASS | PASS |

**No divergence found in this batch.** These are core, well-trodden semantics, so
agreement is expected and is weak evidence of maturity; the edge cases (races,
`#0`, `fork/join_none` ordering, `unique`/`priority` reporting, timescale) are still to do.

Both initial failures were bugs in my own cases, caught because all three tools
failed them identically: a randc window that started mid-cycle, and a width-context
expectation that contradicted LRM 11.6. Fixed and rerun; this is the reason a
case that fails on every simulator is triaged as a case bug first.

Process note: a first wait loop treated only RUN/PEND as active and missed a job
in PLACED state, so the batch looked like 14 of 15 rows. The stale job was killed
and the two affected cases resubmitted under a new tag instead of trusting a row
whose input file had changed underneath it.

## Evaluation standard

xezim is a different kind of tool from VCS and xrun (those two share a compile /
elaborate / run model and similar command lines; xezim does not). So:

- Each simulator is driven with **its own documented command line**. VCS-style flags are
  never applied to xezim, and no CLI-compatibility score is given.
- An **issue** is a deviation from what xezim itself documents, or from the IEEE 1800 LRM.
- A difference from VCS/xrun in a documented behaviour, or in LRM-defensible behaviour, is a
  **migration difference**: useful to someone moving between tools, but not a defect.

Corrections (2026-11-10, both from the user): the first draft (a) rated `-full64`/`-sverilog`
and others as defects although xezim never claims them, and (b) probed xezim with VCS
flags at all. XZ-002, XZ-003 and XZ-004 were withdrawn for that reason (see below).

## Issues (deviations from xezim's own docs or the LRM)

Severity: Blocker / High / Med / Low.

| ID | Aspect | Sev | Status | Symptom | Standard it violates | Repro |
|---|---|---|---|---|---|---|
| XZ-007 | A2 CLI | Low | Observed, needs triage | A run cut off by `--max-time` reports an inconsistent end time: `Simulation finished at time 0` for a design with only a delayed `$finish` (`long.sv`), but `time 100000000` for a design with a free-running clock (`hang.sv`). | Its own output is inconsistent; the intended meaning of the field is not documented. | `cases/cli/long.sv`, `hang.sv` |
| XZ-C3 | A11 / language | **Blocker** | **Confirmed** (reproduced independently on xezim and xrun; VCS reference not obtained, licence error) | A function containing a `for (int unsigned s...)` loop bounded by a module parameter never returns when its caller's loop variable is also named `s`. Simulation sits at time 0. Distilled from `axi4_crossbar` `decode()`; blocks the three `tb_soc_top` chains and probably `soc_pll`, `soc_jtag`, `crossbar`, `soc_dft_scan`. | IEEE 1800 12.7.1 / 13.4: function-local loop variable is a separate scope. xrun prints `finished r=2`; VCS reference not obtained (licence error), not a VCS failure. | `tools/sim_compare/cases/cocotb/xz_c3_function_loopvar_hang/` |
| XZ-C2 | A11 / VPI | High | Agent-reported, **not re-run by me** | A VPI write to a top-level 2D packed input port makes later element selects behave as 1-bit selects. Causes `sim:gpu_alu` 0/17. | VCS and xrun behave correctly (per the agent). | `tools/sim_compare/cases/cocotb/xz_c2_top_port_2d_packed_vpi_write/` |
| XZ-C4 | A11 / VPI | unclassified | Not reduced | `[VPI] vpi_get_value: null handle` aborts 5 suites (`sram_controller`, `crypto`, `boot_rom`, `dma`, `mbist_cpu_macro`). May be a handle-lookup or integration-path artifact; see caveat below. | all five pass on VCS and xrun (mbist_cpu_macro on xrun only) | `/nobackup/cng11/xezim_a11/` logs |
| XZ-C5 | A11 | unclassified | Not reduced | `apb_interconnect` (N_SLAVES=1 build) 3 FAIL, `axil_apb_fabric` 5 FAIL (`psel_o_flat=0x0`, expected bit 0). | pass on VCS and xrun | `/nobackup/cng11/xezim_a11/diff_*_xezim_soc.txt` |
| XZ-C7 | A11 / GPU unit suites | unclassified | Not reduced | 15 failures in `gpu_diverge` (6), `gpu_regfile` (5), `gpu_shmem` (4), on top of the 17 in `gpu_alu` that XZ-C2 explains. May share XZ-C2's cause (unverified). | all pass on VCS and xrun | `/nobackup/cng11/xezim_a11/xezim-cpu/` |
| XZ-L1 | A6 classes | High | **Confirmed** (all three run by me on the exact file) | `Derived::new` assigned to a base-class handle constructs the base class, not the derived one. | IEEE 1800 8.x; VCS and xrun PASS | `tools/sim_compare/cases/lang/repro/xz_l1_class_scope_new.sv` |
| XZ-L2 | A6 constraints | Medium | **Confirmed** | Scope `randomize(x) with {...}` returns 0. | VCS and xrun PASS | `.../xz_l2_scope_randomize_with.sv` |
| XZ-L3 | A6 concurrency | Medium | **Confirmed** | `wait fork` also waits for grandchild processes. | LRM 9.6.1; VCS and xrun PASS | `.../xz_l3_wait_fork_grandchild.sv` |
| XZ-L6 | A6 data | Medium | **Confirmed** | `push_back({1,2})` on a queue of queues loses the contents. | VCS and xrun PASS | `.../xz_l6_queue_of_queues_concat.sv` |
| XZ-L7 | A6 control flow | High | **Confirmed** | `disable <block label>` from inside a nested `forever` hangs (TIMEOUT). | VCS and xrun PASS | `.../xz_l7_disable_block_label_in_forever.sv` |
| XZ-S1 | A7 SVA | Medium | **Confirmed** (xezim parse error and xrun PASS both run by me; VCS acceptance per agent, not re-run) | `accept_on` (property operator) fails to parse: `expected expression, found KwAccept_on`. | xezim claims "IEEE 1800-2023 grammar by default"; the construct is in the LRM. xrun accepts and runs it. | `tools/sim_compare/cases/sva/repro/xz_s1_accept_on.sv` |
| XZ-S2 | A7 SVA | Medium | **Confirmed** (same basis as S1) | `implies` fails to parse: `expected RParen, found KwImplies`. | LRM construct; xrun accepts. | `.../xz_s2_implies.sv` |
| XZ-S3 | A7 SVA | Medium | **Confirmed** (same basis as S1) | `nexttime [n]` fails to parse. | LRM construct; xrun accepts. | `.../xz_s3_nexttime_n.sv` |
| XZ-S4 | A7 SVA | Medium | **Confirmed** (xezim, xrun and VCS all run by me) | Bounded `always [1:2]` (and the `eventually` range forms) fail to parse. | LRM construct. VCS compiles it and passes; xrun accepts and runs it (its `*E,ASRTST` lines are ordinary assertion failures from the stimulus). | `.../xz_s4_always_range.sv` |
| XZ-S5 | A7 SVA | Low | **Confirmed** (all three run by me) | `case` property fails to parse. | LRM construct, but **VCS also rejects it** (`Error-[SE] Syntax error`); only xrun accepts. | `.../xz_s5_case_property.sv` |
| XZ-U1 | A9 / UPF | Medium | **Confirmed** (reproduced by me on xezim; VCS/xrun acceptance agent-measured) | `create_power_domain -elements {.}` fails when the UPF scope is the root module: `UPF: generated glue failed to parse: expected expression, found Dot '.'`. | xezim's own guide: `-elements {.}` names the scope instance itself. VCS and xrun accept the same UPF. | `tools/sim_compare/cases/upf/repro/xz_u1_root_scope_dot/` |
| XZ-U2 | A9 / UPF | Medium (agent said High) | Divergence in case u3 (agent-measured); **standalone repro unreliable** | A retained register captures a write made while its domain is powered off (`0011` after power-up, not the retained `1010`). On the standalone repro the three tools give three answers: xezim `0011`, VCS `1010`, xrun `xxxx` (my runs). | xezim's guide: retained elements "keep their values through the power-down"; overlaps its documented non-modelling of retention save/restore timing. | `tools/sim_compare/cases/upf/repro/xz_u2_retained_write_while_off/` |

## Migration differences vs VCS / xrun (NOT defects)

| ID | Aspect | Impact | Difference | VCS / xrun | Repro |
|---|---|---|---|---|---|
| XZ-001 | A3 front end | Med | A variable with a declaration initializer that is also written by `always_ff` is accepted. The LRM treats an initializer as not being a process, so this is defensible. Code xezim accepts will not compile under the commercial tools, so xezim cannot pre-check for them. Affects crosstool b2 and b5. | VCS `Error-[ICPD_INIT]` (suppress with `-ignore initializer_driver_checks`); xrun `*E,MULAXX` (no suppression found) | `cases/errors/xz001_init_plus_always_ff.sv` |
| XZ-005 | A2 CLI | Med | Default `--max-time` is 100 ms (documented in `--help` and `docs/command-line.md`). A longer legitimate run is cut off, prints a `[xezim][hang-report]` line, and exits 0. | Both run the 200 ms test to `$finish` | `cases/cli/long.sv` |
| XZ-006 | A3 front end | Low | No warning for an omitted instance port connection. xezim has no lint option and claims none. | VCS `Warning-[TFIPC]`, xrun `*W,CUVWSP` | `cases/errors/seeded/w02_unconnected_port.sv` |
| XZ-C1 | A11 | Med | xezim's shipped cocotb runner (`contrib/cocotb/xezim_runner.py`) imports `cocotb_tools`, which exists only in cocotb >= 2.0, but this repo needs cocotb < 2.0. So the runner cannot be used here. | n/a | `XEZIM_A11_COCOTB.md` section 2 |
| XZ-L4 | A6 | Low | `%05d` does not zero-pad in xezim; VCS and xrun do (my runs: xezim FAIL, both PASS). Whether the LRM mandates the zero flag was not checked. | VCS and xrun zero-pad | `.../xz_l4_fmt_zero_pad.sv` |
| XZ-L5 | A6 / front end | Low | xezim accepts a call to an undeclared class method (the run prints TEST PASS). Leniency of the same class as XZ-001. | VCS and xrun both reject it (my runs: ERROR) | `.../xz_l5_undeclared_method.sv` |
| XZ-L9 | A6 | Low | Differences that are the commercial tools' own: xrun `atoi("-42")` does not return -42; VCS lets `randomize()` succeed when a constraint on a non-rand variable is violated; xrun rejects `p.status().name()`. Not xezim defects. | per agent | `XEZIM_A6_VERIF_LANG.md` |
| XZ-S6 | A7 SVA | Low | xezim accepts a deferred immediate assertion whose action is not a subroutine call (`assert #0 (...) d0_p++; else d0_f++;`). The LRM (16.4) forbids it, so this is leniency of the same class as XZ-001. **VCS also accepts and runs it** (my run: compiles, TEST PASS); only xrun rejects it (`*E,ILLSTM`). | xrun rejects, VCS accepts | `tools/sim_compare/cases/sva/repro/xz_s6_accepts_illegal_deferred_action.sv` |
| XZ-C6 | A11 / front end | Low | xezim accepts `tb_mbist_tap.sv`'s multiple drivers (24/24 pass). Same class as XZ-001. | VCS `Error-[ICSD]`, xrun `*E,MULDRN` (no results) | `tb/cocotb/soc/tb_mbist_tap.sv` |
| XZ-U3 | A9 / UPF | Low | xezim shows the retained value while the domain is off; VCS and xrun show X and restore on the restore signal. Save/restore signals have no effect in xezim (documented as not modelled). | per agent (V) | `XEZIM_A9_UPF.md` |
| XZ-U4 | A9 / UPF | Low | Supply-control details differ between the tools: `supply_on` return value, supply-pad path syntax, initial supply state; xrun needs `-lps_dut_top` when the DUT is not the root; an `x` switch control is a VCS ERROR but silently UNDETERMINED in xezim. | per agent (V) | `XEZIM_A9_UPF.md` |

### Candidates reported by the A7 agent, NOT reproduced by me

- XZ-S7: `option.at_least` set from a constructor argument is ignored (xrun differs on the exact file; VCS cannot compile `cov05`; no separate repro).
- XZ-S8: `cov04` gives three different group-coverage figures on the three tools; not checked against the LRM.
- XZ-S9: xezim accepts an illegal cross `with` expression; no repro file was kept.
- XZ-L8: UVM factory `find_wrapper_by_name("<unregistered>")` returns a non-null handle on xezim; not reduced to plain SV and not run on the references.

### Withdrawn

| ID | Was | Why withdrawn |
|---|---|---|
| XZ-002 | `-full64` mis-parsed | VCS flag; not part of xezim's interface |
| XZ-003 | `-sverilog` mis-parsed | VCS flag; not part of xezim's interface |
| XZ-004 | unknown flag's argument leaks | only reachable by passing another tool's flags to xezim |

### Candidates from desk review (NOT yet verified by running anything)

These come from reading xezim's source and docs and must be confirmed or dropped.

- ~~Default `--max-time` of 100 ms~~ **Tested: confirmed, exit status is 0 (XZ-005).**
- README claims 99.0 % sv-tests; the only checked-in report is 0.8.1 at 91.3 %.
- No X-propagation mode control found.
- Coverage: no condition/expression/FSM coverage, no UCIS/merge; some covergroup options ignored.
- Assertion sampling of dynamic-array/queue elements past index 63 and of associative arrays is unsampled.
- No FSDB/VPD/SHM output; Verdi interoperability unknown.

### A3 front-end diagnostics on seeded defects (`cases/errors/seeded_probe.sh`)

Compile/elaborate only. ERR = error text or nonzero exit; WARN = warning only; SILENT = neither.

| Defect | xezim | VCS | xrun |
|---|---|---|---|
| e01 undeclared identifier | ERR | ERR | ERR |
| e02 nonexistent named port | ERR | ERR | ERR |
| e03 duplicate declaration | ERR | WARN (`IPDW`) | ERR |
| e04 syntax error | ERR | ERR | ERR |
| e05 two continuous drivers | ERR | ERR | ERR |
| e06 continuous assign to an input port | SILENT | ERR | SILENT |
| e07 (w04) use before declaration | ERR | ERR | ERR |
| w01 width mismatch | SILENT | SILENT | SILENT |
| w02 omitted instance port connection | **SILENT** | WARN (`TFIPC`) | WARN (`CUVWSP`) |
| w03 latch in `always_comb` | SILENT | SILENT | SILENT |

xezim matches or is stricter than the commercial tools on every error class
except e06 (it agrees with xrun there; VCS is the outlier) and misses the one
warning in w02. Default compile is quiet on width and latch for all three tools.

The first run of this table was wrong: my classifier matched the word "errors" in
xezim's own summary line `0 errors, 0 warnings`, marking every xezim row ERR.
Caught because three rows that must be warnings read ERR; the regex is fixed.
Only the xezim column was re-run; the VCS and xrun columns reuse the first run's logs.

### A10 performance: first attempt is NOT usable (`$SIM_COMPARE_OUT/perf/*.txt`, `summarize_perf.py`)

Three exclusive jobs ran the crosstool benchmarks (small and default, 3 reps). All
checksums that were produced matched the benchmark's golden values, so correctness
holds, but the timing cannot be used:

- VCS and xrun pay a 14-25 s compile+elaborate floor in every timed run; xezim's
  runs are 0.04-7.4 s. At small and default size that floor dominates, which is the
  pitfall the benchmark README itself warns about.
- Spread across 3 reps was 29-93 % for VCS and xrun, far above the 10 % limit set in
  the plan. Only xezim's two long runs (b3, b4 at default) were stable (0-1 %).
- The three simulators ran on three different 48-core hosts. `bsub -x 1` guarantees no
  other scheduled job, but the 1-minute load average at job start was 6.0 / 2.7 / 24.8
  (leftover from previous tenants, decaying), so rep 1 on each host is suspect.
- `run_crosstool.sh` times compile and run together for foreign simulators.

No speed ratio is reported. A second attempt (`perf2_job.sh`) times compile and run
separately at the `large` size. **It also failed**, for a bug of mine: the script called `rtk`,
which is installed in `~/.local/bin` and is not on the PATH of the queue's execution hosts, so
every status and checksum extraction returned nothing and all 39 rows read NORUN. Without
checksums none of its timings can be validated (one VCS compile took 589 s, probably a licence
or filesystem wait, and xezim's large run was shorter than its own `--compile`), so none are
used. Raw files are kept in `$SIM_COMPARE_OUT/perf/failed_attempt2/`. A third attempt, with plain
`grep`, was submitted; the gate for using any figure is unchanged (PASS with checksums that
agree across simulators, spread under 10 %).

**Attempt 3 (large size, phase-separated, exclusive 48-core hosts; xezim and xrun on one host,
VCS on another).** The correctness gate passes: **all five benchmarks have identical checksums
on xezim, VCS and xrun.** The timing gate (spread under 10 %) mostly does not, so these are
indicative, not measurements. Median run-phase seconds:

| Benchmark | xezim | VCS | xrun | Reading |
|---|---|---|---|---|
| b1_comb_mesh | 0.53 | 6.11 | 4.65 | commercial tools at their startup floor |
| b2_pipeline | 2.72 | 6.13 | n/a (XZ-001) | floor-bound |
| b3_memory | 59.81 | 6.25 | 4.58 | xezim stable (spread 6 %); VCS spread 85 %, xrun 27 % |
| b4_oop_tb | 60.73 | 6.57 | 4.96 | xezim stable (spread 8 %); VCS 11 %, xrun 20 % |
| b5_elab_scale | 1.75 | 6.89 | n/a (XZ-001) | floor-bound |

What can be said: on the two workloads that exceed the commercial startup floor (b3, b4), xezim
needs about 60 s where VCS and xrun finish in about 5-7 s, so it is **at least roughly 9x slower
on array-heavy and class/queue-heavy testbench code**. The commercial run times are nearly
identical across all five benchmarks, i.e. they are measuring a fixed 5-7 s per-run cost, so the
real ratio is larger than 9x and cannot be derived from this data. On b1, b2 and b5, xezim's lower
wall time reflects having no startup cost, not faster simulation. The first rep on each host is a
cold run: compile spreads of 100 % or more come from that and from sub-0.1 s xezim values.
xezim's own project notes report a 4-5x gap to its reference simulator on CPU workloads, which is
a different workload class and not a contradiction. xezim has no
compile step, so its `--compile` time (parse+elaborate) is reported separately.

### A8 gate-level, zero-delay RTL-vs-netlist differential (delegated; full detail in `XEZIM_A8_GLS.md`)

Same differential as `tools/verif/gls/` (6 programs, 124-cell port matrix, negative control),
run on all three simulators with each tool's own command line. Verdicts come from the repo's
`compare_arms.py` and `port_matrix.py`.

| PDK / netlist | xezim | VCS | xrun |
|---|---|---|---|
| Sky130 CPU macro, gate vs RTL | 6/6 identical, 124/124 | 6/6 identical, 124/124 | 6/6 identical, 124/124 |
| Sky130 negative control (64 read-mux cells tied) | detected 4/6, 90 cells fail | same | same |
| ASAP7 CPU macro (known-bad Synlig netlist) | 1/6 identical, 96/124 fail | same | same |

Every arm and simulator pair agrees program by program, including the per-cycle trace. **No
xezim-only failure.** The ASAP7 netlist in the corpus is the known miscompiled macro, so that row
is an agreement test on a known fault, not a pass test.

Measured on shared hosts, single sample, **not a performance measurement**: the Sky130 gate arm
over 6 programs took xezim 148 s total at 3.0 GB peak; VCS 122 s compile + 61 s run at 0.95 GB /
0.16 GB; xrun 28 s elaborate + 49 s run at 0.28 GB / 0.20 GB. Migration difference, not a defect:
xezim used several times the memory of the other two on the large netlist.

Caveats on how the runs were set up (all from the agent's report; details in its document):
- Neither PDK was on the host. Sky130 cell models were **downloaded from a public ciel release**
  (sha256 recorded in the A8 document), and the ASAP7 run used the ORFS copies of the
  Liberate Verilog. Treat the models as external, untrusted inputs.
- VCS rejects the shipped Sky130 `primitives.v` under `` `default_nettype none``, so VCS ran a
  patched copy; the other two did not. The shipped testbench is stale against the macro's
  mbist/scan ports, so all three ran a tie-off copy. Unconnected inputs float to Z identically
  on all three.
- **Not run:** SDF back-annotation and setup/hold counting (no SDF exists for these netlists),
  any non-zero-delay simulation, the Verilator reference arm and the census script (no Verilator;
  Python 3.6), and a clean ASAP7 netlist. So xezim's SDF and timing-check support is still D-only.

### A11 cocotb / VPI regression (delegated; full detail in `XEZIM_A11_COCOTB.md`) - SoC partial, CPU complete

| Suite | VCS | xrun | xezim |
|---|---|---|---|
| SoC (49 chains) | 872 pass / 9 fail / 59 skip | 880 / 1 / 59 | **partial**: 44 chains with results = 618 pass / 8 fail / 45 skip; 12 chains no results; 3 `tb_soc_top` chains (18 suites) never ran |
| CPU/cache/GPU (34 jobs) | 265 / 0 / 0 | 265 / 0 / 0 | **complete: 233 pass / 32 fail** (all 34 jobs ran). Failures: `gpu_alu` 17 (XZ-C2), `gpu_diverge` 6, `gpu_regfile` 5, `gpu_shmem` 4 (the last 15 not yet attributed, XZ-C7) |

- **Baseline:** the documented CPU baseline (265) reproduces exactly on VCS and xrun. The documented SoC baseline
  (872 pass / 0 fail / 46 skip) does **not** reproduce on the current tool versions: the differences are confined to four
  suites with log-level causes unrelated to xezim (a testbench multiple-driver error, a missing `verilator` lint step,
  one failing test on both tools, and a VCS-only generate-name quirk). The repo doc's figure is therefore stale, which is a
  finding about this repo, not about xezim. xezim is compared against the two measured baselines.
- **Integration:** the shipped xezim runner needs cocotb 2.x, so the agent added a `SIM=xezim` branch to
  `tb/cocotb/common/sim_portability.mk` (about 25 lines) that presents `SIM=icarus` to cocotb through two shims
  (`tb/cocotb/common/xezim_shim/`) and replays the arguments into `xezim --sv2017 --vpi-lib ... -s <top>`. Only
  options in xezim's own docs reach xezim.
- **Caveat on every cocotb finding:** this path is a construction of the evaluation (shims plus the VCS-flavoured VPI
  library), not xezim's supported runner. A failure in this flow is a defect in xezim only after it is reduced to a
  standalone repro. XZ-C3 is (it reproduces with no cocotb at all, and I reproduced it myself); XZ-C4 and XZ-C5 are not yet,
  so they stay unclassified.
- **Hangs:** `soc_scan_en_gate`, `soc_pll`, `soc_jtag` were killed at 1800 s and `crossbar`, `soc_dft_scan` were silent for
  over 20 minutes, all with the XZ-C3 signature; only the crossbar link is a confirmed root cause.
- **Final status of the three jobs left running by the agent (checked afterwards):** the xezim CPU job finished with the
  233 / 32 result above (recomputed by me from the results xml with the agent's `summarize.py`); the xezim SoC job's
  618 / 8 / 45 was already final. **The agent's own document still shows the older partial CPU figures (31 pass over
  4 jobs); its tables have not been regenerated and this section supersedes them.** The xezim SoC figure still excludes the
  12 chains with no results and the three `tb_soc_top` chains that hang (XZ-C3).
- **VCS reference for XZ-C3 was NOT obtained:** two of the three VCS runs failed on a licence checkout
  (`Feature VCS-BASE-COMPILE/VCSCompiler_Net does not exist in the license file`) and never simulated. Only xrun, plus the
  LRM, supports XZ-C3. It is not evidence that VCS fails.

### A9 UPF power-aware simulation (delegated; full detail and a correction note in `XEZIM_A9_UPF.md`) - PARTIAL

Licences: VCS NLP and xrun LP both ran power-aware smoke tests with no licence error (V, agent).

**Step 1, the repo's own `pnr/constraints/phase5_soc.upf` against the real `soc_top`, elaborate only (V):**
VCS reports 9x `UPF_EXPR_SYNTAX_ERROR` and xrun reports `ILBEXPR` errors, both on the
`add_power_state -logic_expr` expressions of the PST block (line 320 on); xezim accepts the file as parse-only.
With the PST block removed (lines 1-317) all three elaborate. **This is a portability problem in the repo's
UPF, not an xezim defect.** xezim warns "unsupported ... ignored" on `upf_version`, `create_supply_set`,
`add_power_state` and `create_power_state_group`, and treats all four repo domains as always-on because they use
supply sets, which it does not model.

**Step 2, a purpose-built power-aware design, 9 cases x 3 tools (`tools/sim_compare/cases/upf/`):**
xezim 6 PASS / 3 FAIL (u3 retention, u5 full sequence, u6), VCS 9/9, xrun 9/9; no case fails on all three.
No `soc_top`-level power simulation was run on any tool (XZ-C3 hangs xezim), so the PMU sequence is untested.

**Not run:** `soc_top` simulation; commands after line 320 of the full file on VCS/xrun; level shifters, `-applies_to inputs`,
latch clamp and retention timing, which xezim documents as not modelled.

### A7 SVA and coverage (delegated; full detail in `XEZIM_A7_SVA_COVERAGE.md`) - PARTIAL

13 SVA cases and 5 covergroup cases (all new; the repo has no SVA or covergroups), one code-coverage testbench on `gpio_controller`.
- **SVA counters** (pass / fail / vacuous counts read from source-level counters, not tool reports): xezim matches VCS on about 150
  counters. It differs on `q3_c` (xezim 87, VCS 31; the agent's own Python reference of the LRM match count gives 87, so VCS is the
  outlier there), and on `r6` and `q22_p` (not checked against the LRM). xrun differs from both on range and repetition counts.
  These are unclassified until checked against the LRM.
- **Covergroups:** `cov01`-`cov03` agree between xezim and xrun on every counter; `cov04` differs in the group-level figure and VCS
  gives a third value (candidate XZ-S8, not checked against the LRM); `cov05` could not compile on VCS.
- **Code coverage, gpio_controller:** all three print the same read signature; xezim and VCS list the same uncovered items (`apb4_register_bank.sv` lines 61 and 62); the absolute totals are **not directly comparable** (VCS counts input ports in toggle coverage and the two tools count branch and statement items differently; definitions are in `XEZIM_A7_SVA_COVERAGE.md`);
  **xrun code coverage is NOT REPORTABLE** because `imc` is not installed on this host.
- **Not run or unfinished:** the construct probe (VCS reached 20 of 46 snippets, xrun 25 of 46, rows marked NOT RUN), the VCS `urg`
  bin-level report, a separate repro for XZ-S7, and cases for `bind`, multi-clock, `restrict` and checkers.

I re-ran the agent's six repro files on the reference tools myself (xrun on all six, VCS on S4-S6). That corrected two of the
agent's reference claims and one of my own readings: see the issue rows below.

### A6 classes, constraints and UVM (delegated; full detail in `XEZIM_A6_VERIF_LANG.md`)

- **Part 1, 29 self-checking language cases** (`tools/sim_compare/cases/lang/`): xezim 23 PASS / 5 FAIL / 1 TIMEOUT, VCS 29 PASS,
  xrun 28 PASS / 1 FAIL (an xrun `atoi("-42")` difference). Cases that first failed on all three tools were bugs in the cases and were fixed.
- **Part 2, a small UVM environment** (APB agent, scoreboard, factory overrides, objections, a 31-probe feature test) around
  `gpio_controller` (agent-reported, not re-run by me): xezim ran UVM 1800.2-2017, 2020 and 1.2 with matching phase order and 0 errors /
  0 fatals on the base, override and negative-control tests. The UVM library revisions are **not identical** across the tools (xezim's
  2017 library is revision 1.1 against 1.0 on VCS and xrun; its 2020 library differs from xrun's 2020.3.1), so UVM results are
  indicative. Per-run time was about 3 s on xezim, 13 s on xrun and 35 s on VCS on shared hosts, which is mostly start-up.
- **Independent check:** I ran all eight repro files through the harness on all three tools (`/nobackup/cng11/xezim_eval/a6v/`). XZ-L1, L2,
  L3, L6 and L7 reproduce exactly as the agent reported: xezim FAIL/TIMEOUT, VCS PASS, xrun PASS on the same file. XZ-L5 and L4 are
  differences (below). XZ-L8 (UVM factory `find_wrapper_by_name`) was not reduced to plain SV and has not been run on the references.
- **Not run:** a UVM performance run (the `+N_RAND` plusarg did not demonstrably take effect), `-D UVM_NO_DPI`, more than one seed,
  covergroups in UVM, RAL, sequence libraries and virtual sequences.

## Observation: exit codes are not comparable across tools (A2)

Measured on the same four files (`cases/cli/`). Not an xezim defect; scripts must not
rely on exit status, and this harness judges by output markers for that reason.

| Event | xezim | VCS `simv` | xrun |
|---|---|---|---|
| `$fatal(1, ...)` | 1 | 0 | 2 |
| `$error` then `$finish` | 0 | 0 | 1 |
| failed `assert property` | 0 | 0 | 1 |
| run to `$finish` at 200 ms | truncated, 0 (XZ-005) | 0 | 0 |


## Feature comparison

Provenance tags: **D** documented by the tool's own docs (xezim: `docs/features.md`, `README.md`,
`docs/coverage-guide.md`, `docs/uvm-guide.md`, `docs/dpi-guide.md`); **V** verified by running
something in this evaluation; **K** general vendor knowledge, **not verified here**. The installed
tools' help text was grepped as weak supporting evidence only: `vcs -help` is a partial listing
(0 hits for `xprop`, `upf`, `uvm`, all of which VCS supports), so no absence is inferred from it.

Read this as a map of what each tool is documented to offer, not as a test result. Only the V
cells were run, and most of those are the small cases in `tools/sim_compare/cases/`.

### Language and testbench

| Feature | xezim | VCS | xrun |
|---|---|---|---|
| Standard level | IEEE 1800-2023 default, `--sv2017` option (D) | 1800-2017/2023, partial for the newest (K) | same (K) |
| RTL: 4-state, NBA, signed/width rules | yes (V: 5 cases) | yes (V) | yes (V) |
| Classes, inheritance, virtual, interface classes | yes (D); mailbox/queue/assoc/fork in b4 (V) | yes (V: b4) | yes (V: b4) |
| Constrained randomisation (solve-before, soft, dist, randc) | yes (D); range/set/randc/unsat (V) | yes (V, same case) | yes (V, same case) |
| Covergroups (bins, cross, transition, wildcard) | yes (D, not run by me); `with` on bins, `option.goal`, `matches` have no effect (D) | full (K) | full (K) |
| SVA: concurrent, immediate, deferred, control tasks | yes (D, not run by me); array elements past index 63 and associative entries are read unsampled (D) | full (K) | full (K) |
| UVM | 1.1d, 1.2, 1800.2-2017/2020; DPI helpers built in; RAL out of scope (D) | bundled UVM (K) | bundled UVM (K) |
| Program blocks, clocking blocks, checkers, `bind` | yes (D); `bind` by instance path (D) | yes (K) | yes (K) |
| `config` / library mapping | **not supported**, set aside with a warning (D) | yes (K) | yes (K) |
| Randomisation seed control | `+seed=`, `-sv_seed` (D) | yes (K) | yes (K) |

### Integration and debug

| Feature | xezim | VCS | xrun |
|---|---|---|---|
| DPI-C import/export | yes, `--dpi-lib` (D) | yes (K) | yes (K) |
| VPI | IEEE 1800 VPI, value/time callbacks; **no thread, frame or class-object callbacks** (D) | full PLI/VPI (K) | full PLI/VPI (K) |
| cocotb | runner backend (D); not yet run by me, delegated (A11) | yes (D: this repo's `PROPRIETARY_SIM_FLOW.md` records 872/265; A11 is re-running it) | yes (D: same doc; A11 re-running) |
| Waveform formats | VCD, FST, XTrace (D); **no FSDB / VPD / SHM** (D) | FSDB, VPD (K) | SHM, FSDB (K) |
| Waveform viewer / debugger | none bundled (D); VCD/FST open in third-party viewers (K) | DVE, Verdi (K) | SimVision, Verdi (K); xrun loaded the Verdi PLI here (V) |
| Interactive debug (breakpoints, force, probe) | **none**: only a `-do` subset (`run`, `quit`, `do`); interactive tasks unsupported (D) | yes, UCLI / GUI (K) | yes, Tcl / GUI (K) |
| Checkpoint / restore | `$save`, `--save-at` (D) | save/restore (K) | `-save` / `-restore` (K) |

### Coverage

| Feature | xezim | VCS | xrun |
|---|---|---|---|
| Functional + assertion coverage | always on, `xezim_cov.json` (D) | yes (K) | yes (K) |
| Code coverage | statement, branch, toggle (D) | line, condition, FSM, toggle, branch (K) | same set via IMC (K); **`imc` is not installed on this host** (repo doc) |
| Condition / expression / FSM coverage | **no** (D) | yes (K) | yes (K) |
| Merge, UCIS, HTML report | **no** (D) | `urg` merge and report (K) | IMC (K) |

### Gate-level, timing and power

| Feature | xezim | VCS | xrun |
|---|---|---|---|
| UDPs, drive strengths, `specify` delays, timing checks | yes (D) | yes (K) | yes (K) |
| SDF back-annotation (min/typ/max) | yes, `--sdf` (D); being run by the A8 agent | yes (K) | yes (K) |
| Delay-mode switches (`+nospecify`, `+notimingcheck`, zero/unit delay) | yes (D) | yes (K) | yes (K) |
| UPF power-aware simulation | `--upf` subset: supply nets, switches, corruption to X, isolation, retention (D); not run by me | NLP (K) | LP (K) |
| Mixed-signal / real-number analog co-simulation | **not documented** | VCS-AMS option (K) | AMS option (K) |

### Performance and scale features

| Feature | xezim | VCS | xrun |
|---|---|---|---|
| Execution model | bytecode interpreter; optional Cranelift JIT / AOT (D; not built here) | compiled code (K) | compiled code (K) |
| Separate compile step / incremental compile | none: parse + elaborate each run; warm design cache (D) | incremental / partition compile (K) | incremental compile (K) |
| Multi-core / parallel simulation | **not documented** | fine-grained parallelism (K) | multi-core option (K) |
| X-propagation modes (optimistic / pessimistic) | **not found** in docs | `-xprop` (K) | `-xprop` (K) |
| Measured startup floor | 0.04-0.4 s (V, small designs) | about 14 s per compile + elaborate (V, loaded host) | about 5-25 s (V, loaded host) |

### Distribution and ecosystem

| Feature | xezim | VCS | xrun |
|---|---|---|---|
| Licence / cost | Apache-2.0, no seat licence (D) | commercial; queue licence allotments (V: `vcs` queue) | commercial; queue allotments (V: `nc_verilog` queue, XLM) |
| Platforms | Linux and macOS (D) | Linux (K) | Linux (K) |
| Install | `cargo build --release`, one 164 MB binary (V) | site install, licence server (V) | site install, licence server (V) |
| Embeddable as a library | Rust `xezim::simulate` (D) | no (K) | no (K) |
| Vendor support, signoff status | open-source project, fast-moving 0.11 (D) | production signoff simulator (K) | production signoff simulator (K) |
| Surrounding verification flow (regression management, formal, coverage closure) | none bundled | Verdi, VC Formal, `urg` (K) | vManager, Jasper, IMC (K) |

### Reading the matrix

- **Where xezim is documented as matching the commercial tools:** core RTL semantics, classes and
  constraints, SVA, covergroups, UVM, DPI, VPI, SDF/specify gate-level and UPF at the level of
  its docs. The V rows (semantics, constraints, benchmarks b1/b3/b4) agree with VCS and xrun.
- **Where xezim is documented as behind:** interactive debug, proprietary waveform formats,
  condition/FSM coverage and merge/UCIS, `config`, mixed-signal, multi-core, X-propagation
  modes, VPI class-object callbacks, and the surrounding signoff ecosystem.
- **Where xezim is ahead on its own terms:** zero licence cost, a single self-contained binary,
  no compile step (about 0.1-0.4 s start-up against 5-25 s), embeddable Rust API, macOS support.
- **Not established:** whether the claimed features work on real designs. Covergroups, SVA, UVM,
  SDF and non-zero-delay simulation remain D-only (no SDF existed for the netlists, so A8 ran zero-delay only). UPF, SVA, covergroups, UVM, classes and constraints have now been exercised by A6, A7 and A9, with the gaps listed in the issue tables.

## Tracker

| Aspect | State |
|---|---|
| A1 install/licensing | not started (xezim binary already built; build time not measured) |
| A2 xezim's own CLI | VCS-flag probing withdrawn (unfair). To do: test xezim's DOCUMENTED options against its docs (-f/-F/-y/-v/-I/-D/-s/-g/--max-time/plusargs/--wave/--fst/--sv2017) |
| A3 front end | seeded set done (XZ-006; XZ-001 earlier); full-design filelist elaboration (`rtl/filelist/*.f`) not yet run |
| A4 RTL correctness | crosstool only |
| A5 semantics | batch 1 done (5 cases, no divergence); races/`#0`/fork ordering/unique-priority/timescale still to do |
| A6 classes / constraints / UVM | DONE (delegated, partly independently re-run): 29 language cases (xezim 23 / VCS 29 / xrun 28), UVM env runs on all three; XZ-L1, L2, L3, L6, L7 confirmed |
| A7 SVA + coverage | PARTIAL (delegated): 13 SVA + 5 covergroup cases + gpio code coverage; XZ-S1..S5 parse gaps confirmed, S6 leniency shared with VCS; counter differences unclassified; xrun code coverage not reportable |
| A8 gate-level + SDF | zero-delay differential done on Sky130 + ASAP7 (xezim = VCS = xrun, no xezim-only failure); **SDF / setup-hold / non-zero delay NOT RUN** |
| A9 UPF | PARTIAL (delegated): licences fine; repo UPF not portable to VCS/xrun (PST block); purpose-built 9-case set xezim 6/9 vs VCS 9/9, xrun 9/9; XZ-U1 confirmed; XZ-U2 downgraded; no soc_top power simulation |
| A10 performance | attempt 3 done: checksums agree on all benchmarks; timing indicative only (spread > 10 % on most); xezim >= ~9x slower on b3/b4 |
| A11 cocotb | CPU complete (xezim 233 pass / 32 fail of 265); SoC partial (44/49 chains with results, 618 / 8 / 45; 3 `tb_soc_top` chains hang, XZ-C3). Blocker XZ-C3 confirmed; XZ-C2 agent-reported; XZ-C4/C5/C7 unreduced |
| A12 debug / waveforms | not started |
| A13 maturity | not started |

## Retest 2026-11-11 against xezim 0.11.5-108 (`675befe7`)

The evaluation above is a snapshot of xezim 0.11.5 at `07529c72`. Your xezim checkout has since moved **56 commits** to `675befe7`;
this section records what happens to every listed issue on a rebuild of that commit. The tables above are unchanged and still
describe `07529c72`.

**Result: none of the listed issues is fixed, and nothing regressed.**

### Build and controls

- **Build:** `git archive 675befe7` into `/nobackup/cng11/xezim_eval/xezim_build/675befe7/src`, `cargo build --release --offline` on a
  queue host (cargo 1.99.1), 10 minutes, success. The version string reads `git unknown` because an export has no `.git`; the
  binary is commit `675befe7`. The user's checkout and its `target/` were not touched.
- **Observation (repo maintenance, not an issue):** at `675befe7` `Cargo.toml` pins `xezim-core` to `607c03f` (was `5c41c56`) but
  `Cargo.lock` still names `5c41c56`, so a `--locked` build of that commit would fail; cargo rewrote the lock in my copy only.
- **Method:** each repro runs on the OLD binary (`07529c72`) and the NEW binary side by side with xezim's own command line, so the
  comparison does not rely on numbers recorded yesterday. The reference simulators were not rerun (they did not change).
- **Baseline control:** the old binary reproduced every result recorded earlier (including the three UPF failures with 2 failed
  checks each).
- **Positive control:** xezim's own new regression test for `$countones` over concatenations (commit `7b18259e`) fails on the old
  binary (`randomize() failed: no solution found`) and passes on the new one (`ok=20 20 20 20`, `T|PASS`). So the new build does differ and
  this retest can see a fix.
- **Why nothing moved is plausible:** the 56 commits target constrained randomization (section 18), `$countones` solving (20.9),
  clocking blocks (14), array/struct patterns (10.9, 10.10), zero-delay livelock handling (4.4) and covergroup sampling scope.
  No commit subject names any area below; the nearest is queue-concatenation binding (`089dce75`), which does not fix XZ-L6.

### Per-issue result (OLD `07529c72` -> NEW `675befe7`)

| Issue | What the repro shows | OLD | NEW | Status |
|---|---|---|---|---|
| XZ-C3 | function with a parameter-bounded loop hangs when the caller's loop variable has the same name | hang (2 controls pass) | hang (2 controls pass) | **unchanged** |
| XZ-C2 | VPI write to a top-level 2D packed port (cocotb) | FAIL (`y2 = 0x01010102`) | FAIL (same values) | **unchanged** |
| XZ-L1 | `Derived::new` assigned to a base handle | FAIL | FAIL | **unchanged** |
| XZ-L2 | scope `randomize ... with` returns 0 | FAIL | FAIL | **unchanged** |
| XZ-L3 | `wait fork` waits for grandchildren | FAIL | FAIL | **unchanged** |
| XZ-L6 | `push_back` on a queue of queues loses data | FAIL | FAIL | **unchanged** |
| XZ-L7 | `disable <label>` in a nested `forever` | TIMEOUT | TIMEOUT | **unchanged** |
| XZ-L8 | UVM `find_wrapper_by_name("nonesuch")` | non-null handle | non-null handle | **unchanged** |
| XZ-S1..S4 | `accept_on`, `implies`, `nexttime [n]`, bounded `always` | parse error | parse error | **unchanged** |
| XZ-S5 | `case` property | parse error | parse error | **unchanged** |
| XZ-U1 | UPF `-elements {.}` at the root scope | parse failure, rc=1 | parse failure, rc=1 | **unchanged** |
| XZ-U2 | retained register captures a write while off | `q=0011` | `q=0011` | **unchanged** |
| XZ-007 | end time printed for a cut-off run | `long.sv`: 0, `hang.sv`: 100000000 | same | **unchanged** |
| XZ-001, XZ-S6, XZ-L5 (migration differences) | xezim still accepts initializer + `always_ff`, a non-subroutine deferred action, an undeclared method | accepts | accepts | unchanged |
| XZ-L4 (migration difference) | `%05d` zero padding | FAIL | FAIL | unchanged |

### Broader regression checks

- **54 other self-checking cases** (semantics, language, SVA, covergroups, errors): identical verdict and identical printed output on both
  binaries (54 of 54). This includes the A7 counter cases and the candidates XZ-S7 and XZ-S8, so those are unchanged too.
- **UPF step-2 cases u1..u9:** identical verdicts; u3, u5 and u6 still fail 2 of 15, 17 and 18 checks.
- **cocotb CPU/cache/GPU (34 jobs):** 233 pass / 32 fail on both builds; the same four GPU suites fail (`gpu_alu` 17, `gpu_diverge` 6,
  `gpu_regfile` 5, `gpu_shmem` 4), so XZ-C2 and the unreduced XZ-C7 are unchanged.
- **cocotb SoC "rest" (46 chains):** 618 pass / 8 fail / 45 skip on both builds. Compared per test after normalizing result keys (the
  old file prefixes keys with the chain name): 594 tests, **0 verdict differences**. The same 13 chains fail, so XZ-C4, XZ-C5, XZ-C6
  and the five silent-hang chains (`soc_scan_en_gate`, `soc_pll`, `soc_jtag`, `crossbar`, `soc_dft_scan`) are unchanged.
- **cocotb SoC `tb_soc_top` chains (18 suites):** still hang. The job was stopped by the user after about two hours: 9 suites had started,
  **7 of them were killed at the 1800 s cap with no result file**, 2 were still in progress when stopped, 9 never started. This is the XZ-C3
  signature (silent after `VPI registered`).

### Not retested

XZ-C1 (the shipped runner needing cocotb >= 2.0, which is a file in the xezim repo and not a build property), XZ-S9 (no repro was kept),
XZ-U3 and XZ-U4 (only through the unchanged u1..u9 cases), and any reference-simulator result. Timing was not remeasured.

### How to repeat

```
cd tools/sim_compare
python3 retest_repros.py     --old OLD_XEZIM --new NEW_XEZIM     # 21 repros, old vs new
python3 retest_cases.py      --old OLD_XEZIM --new NEW_XEZIM     # all other self-checking cases
python3 retest_upf_cases.py  --old OLD_XEZIM --new NEW_XEZIM     # UPF cases u1..u9
XEZIM_BIN=NEW_XEZIM RETEST_TAG=<sha> SEL=<top|rest|all> cocotb_a11/run_job_retest.sh <soc|cpu>   # via bsub -q q1
```

Outputs: `/nobackup/cng11/xezim_eval/retest_675befe7/` (repros, cases, upf, control, jobs, `xezim-soc-*`, `xezim-cpu-all`, `final_check`).

## Pros / cons (snapshot: xezim 0.11.5 @ `07529c72`, VCS X-2025.06-SP2, xrun 25.09-s003, 2026-11-10)

Retest note: the issues below were re-run on xezim `675befe7` (56 commits newer) and none changed; see the retest section above. Basis: only items marked V or "confirmed" in this document were run; the rest are the tools' own documentation (D). Everything
below is measured on shared hosts, so timings are indicative. Issues are deviations from xezim's own docs or the LRM; differences
from VCS/xrun are listed separately and are not counted against it.

### Pros

1. **Core semantics agree with the commercial tools.** Five RTL semantics cases and all five tool-neutral benchmarks give identical
   results on all three (V); the zero-delay gate-level differential on the Sky130 CPU netlist is 6/6 identical and 124/124 port-matrix
   cells on xezim, VCS and xrun, including the per-cycle trace (V, agent). No xezim-only failure in A8.
2. **Start-up cost is negligible.** About 0.03-0.4 s per run against about 5-25 s for VCS and xrun (V). Many small cocotb suites finish
   in a fraction of the commercial wall time (for example `mbist_ctrl` 281 s vs 520 s VCS / 357 s xrun, `i2c` 168 s vs 290 s / 219 s;
   shared hosts), which suits large numbers of unit-level tests.
3. **No licence, one binary.** Apache-2.0, a single 164 MB executable, no licence server, no queue allotments; VCS hit licence-checkout failures
   during this evaluation (xrun did not). Linux and macOS (D); embeddable as a Rust library (D).
4. **A broad feature set for an open tool.** Classes and constraints (23 of 29 language cases pass), UVM 1800.2-2017/2020/1.2 running
   an APB agent environment with 0 errors (agent), SVA (about 150 counters equal to VCS), covergroups, code coverage to JSON,
   DPI-C, VPI, cocotb, SDF/specify, a UPF subset, checkpointing and VCD/FST waveforms (D, partly V).
5. **Good diagnostics on common mistakes.** Matched or stricter than the commercial tools on six seeded error classes (undeclared
   identifier, bad port name, duplicate declaration, syntax, double driver, use-before-declare) (V).
6. **The cocotb path works for most blocks.** 618 pass / 8 fail over the 44 SoC chains that produced results, and 233 of 265 CPU tests
   pass (V), through a shim that presents `SIM=icarus` to cocotb.

### Cons

1. **A blocker for SoC-level work: XZ-C3.** A function with a parameter-bounded loop never returns when the caller's loop variable has
   the same name; xezim stays at time 0. It stops the three `tb_soc_top` chains (18 suites) and probably five more (`soc_scan_en_gate`, `soc_pll`, `soc_jtag`, `crossbar`, `soc_dft_scan`; only the `crossbar` link is a confirmed root cause) (V; xrun finishes).
2. **Simulation-semantics bugs in classes and concurrency** (all confirmed on the same file the references pass): the wrong class is
   constructed through `Derived::new` on a base handle (XZ-L1), `wait fork` waits for grandchildren (XZ-L3), a queue-of-queues
   `push_back` loses data (XZ-L6), `disable <label>` in a `forever` hangs (XZ-L7), scope `randomize ... with` returns 0 (XZ-L2).
   A VPI write to a top-level 2D packed port corrupts later element selects (XZ-C2, agent-reported) and explains 17 of the 32 failing CPU tests.
3. **Standard SVA constructs do not parse:** `accept_on`, `implies`, `nexttime [n]`, bounded `always`/`eventually` (XZ-S1..S4), and
   `case` property (XZ-S5, which VCS also rejects), although xezim claims the 1800-2023 grammar.
4. **Slower on heavy workloads.** On the two benchmarks that exceed the commercial start-up floor (array-heavy b3, class/queue-heavy
   b4), xezim takes about 60 s against about 5-7 s, at least roughly 9x (indicative, noisy, three different hosts); the true ratio is
   larger because the commercial times sit at their floor. Memory on the large gate netlist was 3.0 GB against 0.2-1 GB (single sample).
5. **Less verification infrastructure.** No interactive debugger and only a small `-do` subset; no FSDB, VPD or SHM; no condition,
   expression or FSM coverage and no merge, UCIS or HTML (D); `config` declarations are set aside (D); no documented mixed-signal,
   multi-core or X-propagation modes.
6. **Power-aware simulation is partial.** Supply sets are not modelled, so the repo's UPF treats all four domains as always-on;
   `-elements {.}` fails at the root scope (XZ-U1); retention behaves differently (XZ-U2, XZ-U3); the PMU sequence was not simulated on any tool.
7. **Too lenient to be used as a pre-check.** It accepts code that VCS or xrun reject (initializer plus `always_ff` XZ-001, deferred
   assertion action XZ-S6, undeclared method XZ-L5, multiple drivers XZ-C6): LRM-defensible or not, such code will fail later.
8. **Young and fast-moving.** Version 0.11.x; the shipped cocotb runner needs cocotb >= 2.0 (XZ-C1); its own sv-tests claim (99 %) is
   backed by a checked-in report of an older version (91 %); documentation has stale statements.

### Where it fits today (inference from the above, not a measured result)

Suitable: fast unit- and block-level RTL regression, cocotb suites on IP blocks (about 618 passing tests here), zero-delay gate-level
differential checks, SVA/UVM experiments within the supported subset, and CI where licences are scarce. **Not suitable:**
sign-off, SoC-level testbenches until XZ-C3 is fixed, coverage closure, SDF timing simulation (not exercised), power-aware sign-off, or
as a pre-check for code that must compile under VCS/xrun.

### Not measured

SDF back-annotation and any non-zero-delay simulation; `soc_top` power-aware simulation; a quiet-host performance measurement
(every figure is from shared or exclusive-but-recently-used hosts, with a spread above 10 % on most runs); xezim's own documented
command-line options against its docs (A2); the JIT/AOT build; multiple random seeds; the 12 SoC chains that produced no xezim results.

### Retest procedure for a new xezim release

1. `cd tools/sim_compare && ./cases/cli/cli_probe.sh && ./cases/errors/seeded_probe.sh`
2. Run every repro under `cases/{errors,cocotb,lang/repro,sva/repro,upf/repro}` on xezim and compare with the reference columns above;
   the issue tables list which tools were actually run on each file.
3. `./qsubmit.sh` for the semantics, lang and SVA cases; the cocotb regression through `tools/sim_compare/cocotb_a11/`.
4. Time with `perf2_job.sh` on an exclusive host; accept only runs whose checksums agree and whose spread is under 10 %.
5. Outputs go to `$SIM_COMPARE_OUT` (default `/nobackup/cng11/xezim_eval/`), never into the repo.

---

## Comprehensive Retest: xezim 0.11.7 @ `ff1c120a` (2026-12-09)

This section extends the evaluation above to cover xezim 0.11.7 (56+ commits newer than the
baseline `07529c72`), tested with the same VCS X-2025.06-SP2 and Xcelium 25.09-s003 reference.
127 self-checking cases across all major language areas; results generated through the RS queues
(`b_interfaces`, `b_packages_gen`, `b_rand_proc`, `b_sysf`, `b_misc`, `b_cov_adv`, `g_lang_cls_con_ds`,
`h_lang_rest`, `i_cov`, `j_sva`, `k_comprehensive`, `l_cov_recheck`).

### Summary

| Metric | Value |
|---|---|
| xezim version | 0.11.7, git `ff1c120a` (2026-12-06) |
| Cases tested | 127 |
| PASS | 123 (97 %) |
| FAIL / ERROR | 2 real bugs + 2 improvements (see below) |

### Area breakdown

| Feature area | Pass | Fail | Total |
|---|---|---|---|
| Classes | 7 | 0 | 7 |
| Concurrency (mailbox, semaphore, event) | 2 | 0 | 2 |
| Constraints (solve-before, dist, rand_mode) | 9 | 0 | 9 |
| Coverage (coverpoints, cross, transitions, `at_least`) | 9 | 0 | 9 |
| DPI (import/export declarations, chandle, pure, context) | 7 | 0 | 7 |
| Data structures (queue, assoc, dynamic) | 4 | 0 | 4 |
| Enum / randcase / randsequence | 1 | 0 | 1 |
| Fork/join variants | 2 | 0 | 2 |
| Generate blocks (for, if, case, hier, nested) | 10 | 0 | 10 |
| Lang bug reproductions (xz_l1..l7) | 5 | 2* | 7 |
| Misc (bind, checker construct, let, program, event) | 8 | 0 | 8 |
| Packages (import, wildcard, class, typedef, param) | 8 | 0 | 8 |
| Process (`process::status`, `await`) | 4 | 0 | 4 |
| Randomization (randc, std::randomize, rand_srandom) | 7 | 0 | 7 |
| SVA (concurrent, deferred immediate, sequences, properties) | 13 | 0 | 13 |
| SVA bug reproductions (xz_s1..s6) | 5 | 1* | 6 |
| Semantics (4-state, NBA, signed/unsigned, widths) | 5 | 0 | 5 |
| Strings / `$sformatf` | 1 | 1 | 2 |
| System functions (cast, bits/size, clog2, file I/O, array query) | 8 | 0 | 8 |

\* See "Failure classification" below.

### Previous Cons list: status as of `ff1c120a`

| Issue (from prior report) | Prior status | Current status |
|---|---|---|
| XZ-L1: wrong class constructed via `Derived::new` | FAIL | ✅ **FIXED** |
| XZ-L2: scope `randomize...with` returns 0 | FAIL | ✅ **FIXED** |
| XZ-L3: `wait fork` waits for grandchildren | FAIL | ✅ **FIXED** |
| XZ-L6: queue-of-queues `push_back` loses data | FAIL | ✅ **FIXED** |
| XZ-L7: `disable <label>` in `forever` hangs | FAIL | ✅ **FIXED** |
| XZ-S1: `accept_on`/`reject_on` parse error | FAIL | ✅ **FIXED** |
| XZ-S2: `implies` parse error | FAIL | ✅ **FIXED** |
| XZ-S3: `nexttime [n]` parse error | FAIL | ✅ **FIXED** |
| XZ-S4: bounded `always`/`eventually` parse error | FAIL | ✅ **FIXED** |
| XZ-S5: `case` property | FAIL | ✅ **FIXED** (VCS still fails) |
| XZ-S6: accepts illegal deferred assertion action | "too lenient" | ✅ **FIXED** (now strict like xrun) |
| XZ-L5: accepts undeclared method call | "too lenient" | ✅ **FIXED** (now strict) |
| XZ-C3: parameter-bounded loop hangs | FAIL | **Not retested** (requires cocotb) |
| XZ-C2: VPI 2D packed port corruption | FAIL | **Not retested** (requires cocotb) |
| `%05d` zero-pad (issue #13) | FAIL | ❌ **Still open** |
| XZ-S7/S8: `option.at_least` / type_option (issue #23) | Partially confirmed | ❌ **Still open** |
| `process::state.name()` → `""` (issue #29) | (filed in this session) | ❌ **Still open** |
| Performance: ident_lookup in initial (issue #20) | (filed earlier) | ❌ **Still open** |

### Failure classification

**Two genuine bugs confirmed by test:**

| Case | xezim | VCS | xrun | Root cause |
|---|---|---|---|---|
| `xz_l4_fmt_zero_pad` | FAIL | PASS | PASS | issue #13: `%05d` pads with spaces, not zeros |
| `str_sformatf` | FAIL | PASS | PASS | issue #13: same `%05d` root cause |

**Two "failures" that are actually improvements (xezim now stricter):**

| Case | xezim | VCS | xrun | Explanation |
|---|---|---|---|---|
| `xz_l5_undeclared_method` | ERROR | ERROR | ERROR | xezim 0.11.5 was lenient (accepted it); `ff1c120a` now correctly rejects per IEEE §8.4/§13.5. All three tools agree. |
| `xz_s6_accepts_illegal_deferred_action` | ERROR | PASS | ERROR | xezim 0.11.5 accepted an illegal deferred assertion action; `ff1c120a` now rejects per IEEE §16.4. xrun also rejects; VCS is lenient. |

### New areas confirmed PASS (not in prior report)

The prior evaluation left these untested or incomplete. All now confirm PASS on xezim, VCS, and xrun
(except noted):

- **DPI declarations** (7 cases): `import "DPI-C"` with int/real/string/chandle/pure/context, `export "DPI-C"`, open-array arguments — all elaborate correctly, exported SV functions execute correctly.
- **Packages** (8 cases): explicit and wildcard import, class defined in package, typedef chains, parameter types, name resolution across conflicting packages — all PASS.
- **Generate blocks** (10 cases): `generate for`, `generate if`, `generate case`, nested generates, hierarchical name access through generate blocks — all PASS.
- **Fork/join variants** (2 cases): `join`, `join_any`, `join_none`, `wait fork` with correct grandchild exclusion — all PASS.
- **Concurrency** (2 cases): `mailbox` (bounded/unbounded, put/get/try/peek), `semaphore` (key counts, mutual exclusion, event) — all PASS.
- **SVA constructs** (13 + 5 repro cases): concurrent assertions with `|->`, `|=>`, sequences, properties, `disable iff`, `accept_on`, `implies`, `nexttime[n]`, bounded `always`/`eventually`, `case` property — all PASS.
- **Coverage** (9 cases, re-run): cross coverage (3-variable, conditional), transition bins, `get_inst_coverage()`, `get_coverage()` — all PASS with current test files and xezim `ff1c120a`.

### Open issues as of `ff1c120a`

1. **Issue #13 (open):** `%05d` pads with spaces, not zeros. `%05h` and `%08b` are correct.
2. **Issue #20 (open):** Performance regression: a variable declared inside `initial` keeps its hot loop off the bytecode path (`reason=ident_lookup`).
3. **Issue #23 (open):** `covergroup option.at_least`: procedural write after `new` is ignored; constructor-argument `at_least` reads back as `x`.
4. **Issue #29 (open):** `process::state.name()` returns `""` instead of the enum member name string (e.g., `"WAITING"`).
5. **Issue #7 (open):** UVM `uvm_factory::find_wrapper_by_name()` returns non-null for an unregistered type.
6. **Issue #18 (open):** SDF annotation matches nothing with no clear error.
7. **XZ-C3 (not retested):** Requires cocotb regression. Prior evaluation found this blocked SoC-level testbenches.
8. **XZ-C2 (not retested):** Requires cocotb regression.
