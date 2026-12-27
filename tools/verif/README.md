# `tools/verif` — static verification-infrastructure checks

## Script index

Run each script with `--help` for its options. The sections after the index describe three scripts in detail.

### Gates

| Script | It fails when |
| :----- | :------------ |
| `check_source_closure.py` | a source list does not hold each package that it imports |
| `check_struct_member_select.py` | RTL takes a select on a struct member |
| `check_elab_strict.py` | strict elaboration rejects the RTL, for example a use before the declaration |
| `check_periph_filelists.py` | a peripheral or NPU module is absent from one of the five file lists |
| `gen_filelist.py --check` | a committed file in `rtl/filelist/` is not in sync with its Makefile |
| `check_registered_outputs.py` | a named output port does not come directly from a flop |
| `check_upf.py` | the UPF file does not agree with the elaborated SoC |
| `check_synth_undef.py` | the synthesis frontend replaced logic with undefined values |
| `check_cpu_netlist_census.py` | the forwarding-select flops are absent from the CPU netlist |
| `check_asap7_routing.py` | the detailed router committed no wires |
| `check_cocotb_results.py` | a cocotb result file is empty or has a failure |
| `pin_lock.py check` | the pins of a hard macro moved |
| `soc_shards.py` | the CI shards do not cover the full suite list |

### Coverage

| Script | Use |
| :----- | :-- |
| `coverage_report.py` | line and toggle coverage for each module, with waivers |
| `functional_coverage_report.py` | merge and gate of the functional coverage |
| `proven_const_bits.py` | list the uncovered toggle points that are constant |
| `stuck_bits_formal.py`, `stuck_bits_waivers.py` | prove that a bit is stuck, then write the waiver lines |

### Equivalence and mutation

| Script | Use |
| :----- | :-- |
| `equiv_sv2v_module.sh` | formal equivalence of one sv2v module with its RTL |
| `equiv_cdc_gray_fifo_depth.sh` | formal equivalence of the deep FIFO with its earlier version |
| `compare_hazard_traces.py` | compare two traces of the hazard unit |
| `mutate_cdc_gray_fifo.py`, `mutate_crypto_scan_wipe.py`, `mutate_pmu_iso_ack.py`, `mutate_sram_obs.py`, `mutate_sram_bypass.py` | mutation campaigns for one test suite each |
| `check_sram_dout_bypass.py` | netlist proof that scan mode cuts the SRAM read data, and that the observe flops see every SRAM input |
| `gls/` | gate-level simulation against the RTL |

### Physical design helpers

| Script | Use |
| :----- | :-- |
| `lef_pin_diff.py` | compare the pins of two LEF files |
| `odb_pins_to_lef.py` | write the pins of an OpenROAD database as a LEF file |
| `collect_r8r_ppa.py` | collect the area and timing of the HLS comparison blocks |

## `check_source_closure.py`

Checks that a Verilog/SystemVerilog source list — a PD `config.json`'s
`VERILOG_FILES`, or a Makefile's `VERILOG_SOURCES`/`*_SOURCES` variable —
**closes over its own imports**: every `import <pkg>::...` used by a file in
the list is satisfied by a `package <pkg>;` declared in another file *also in
that list*.

```bash
python3 tools/verif/check_source_closure.py               # scan the whole repo
python3 tools/verif/check_source_closure.py --json         # machine-readable
python3 tools/verif/check_source_closure.py tb/cocotb/cpu/Makefile
python3 tools/verif/check_source_closure.py pnr/asap7/cpu/config.json
```

Exit 0 if every discovered list closes; exit 1 if any list is missing a
package, references a file that doesn't exist on disk, or contains a Make
variable/`$(shell ...)` idiom the built-in resolver doesn't recognize (in
which case it's reported as an unresolved token rather than silently
ignored).

### Why this exists

Bead `claude_verilog_test-50t`: `tb/cocotb/cpu/Makefile`'s `VERILOG_SOURCES`
never picked up `rtl/soc/axi_pkg.sv` (or `soc_addr_map_pkg.sv`, or the
EX1b/EX1c/EX2 pipeline-retiming split) after the RTL moved onto them —
Verilator failed at elaboration with `Import package not found: 'axi_pkg'`
on every target, and nothing caught it because CI never built that TB (the
maintained regression, `tb/cocotb/soc soc_all`, builds its own source list
and was unaffected). This is the same defect class as bead `v2q`
(`pnr/asap7/cpu/config.json` had the identical gap before that fix): a
hand-maintained file list silently rotting behind RTL package additions,
with no gate anywhere checking the two against each other.

This script is that gate. It's deliberately dependency-free (stdlib only, no
simulator, no `nix develop`) so it can run in the fast/PR CI tier, not just
nightly.

### Scope and known limitations

- Only checks **package closure** (SystemVerilog `import pkg::*`/`import
  pkg::name`), not module-instantiation closure — a list can close on
  packages while still being missing a leaf module. That failure mode
  degrades differently (Verilator reports the specific missing module by
  name at elaboration, versus the `axi_pkg` case where every downstream
  error looked like a mysterious type error) and was judged lower-priority
  to check statically; instantiation closure would need a real parser, not
  regex.
- The bundled Make-variable resolver is a narrow reimplementation of the GNU
  Make idioms actually used in this repo's Makefiles (`:=`, `+=`, `?=`,
  backslash continuation, `$(PWD)`/`$(CURDIR)`, `$(abspath ...)`, and a
  two-entry `$(shell ...)` allowlist: `pwd` / `cd .. && pwd` and a `find
  <dir> -name '<glob>'` pattern) — not a general Make evaluator. A Makefile
  using a `$(shell ...)` call outside that allowlist is reported as an
  *unresolved token* (a real failure, not a false negative) rather than
  silently mis-resolved; extend `_resolve_shell()` if a new one is needed.
- A `config.json`'s `VERILOG_FILES` entries that aren't `dir::`-prefixed
  (e.g. PDK-relative `$PDK_ROOT/...` macro views) are skipped — they aren't
  repo-relative design sources this check can reason about.
- Relative paths in a Makefile resolve against **that Makefile's own
  directory**, not the repo root and not the invoking CWD. `pnr/Makefile`
  has `RTL_DIR := ../rtl` and `PROJECT_ROOT := $(abspath ..)`, both of which
  mean the repo root only when read from `pnr/`. Getting this wrong doesn't
  under-report — it reports every file in the list as missing.
- `pnr/asap7/template/config.json` reports as a gap when scanned in place —
  it's a stencil meant to be copied into a sibling `pnr/asap7/<design>/`
  directory (its `dir::../../rtl/...` paths are one level short from
  `template/`), not a runnable list on its own. Known, not a bug.

### Repo-wide status as of 2026-08-11

This table is a record. The directory `pnr/openlane/` was removed later. Run the script for the present status.
The lists that name a generated sv2v netlist report a missing file until you generate the netlist.

| List | Status |
| ---- | ------ |
| `tb/cocotb/cpu/Makefile:VERILOG_SOURCES` | closes (fixed by bead `50t`) |
| `tb/cocotb/soc/Makefile` (18 source vars) | closes |
| `sim/Makefile:VERILOG_SOURCES`/`CACHE_SOURCES`/`GPU_SOURCES`/`SOC_TOP_SOURCES` | closes |
| `pnr/asap7/{cpu,gpu,soc}/config.json`, `pnr/sky130/{cpu,soc}/config.json` | closes |
| `pnr/Makefile:RTL_SOURCES` (the `make -C pnr lint` list) | closes (fixed by bead `a7k`) |
| `pnr/Makefile:SOC_SV_FILES`/`SKY130_SOC_SV_FILES` (sv2v inputs) | closes |
| `pnr/freepdk45/config.json`, `pnr/librelane/config.json`, `pnr/openlane/config.json`, `pnr/openlane1/config.json` | **gap** — missing `axi_pkg`/`soc_addr_map_pkg`, same defect class as `50t`, predates the M2 AXI4 burst upgrade. Not fixed here (out of scope for a verification-branch bead) — file a follow-up bead against whichever of these flows is still live before relying on them. |
| `pnr/asap7/template/config.json` | reports a gap in place — expected, see above |

Run `python3 tools/verif/check_source_closure.py` to reproduce.

## `coverage_report.py`

Per-module **line + toggle** coverage table from a merged Verilator `coverage.dat`
(GH #216, bead `nkj7`). Driven by `make -C tb/cocotb/soc soc_coverage`, which runs the whole
`soc_all_ci` regression instrumented (`COVERAGE=1`), merges the per-simulation `.dat` files and
calls this script; CI reproduces it nightly in `.github/workflows/soc_coverage.yml`.

```bash
nix develop --command make -C tb/cocotb/soc soc_coverage SIM_BUILD_ROOT=/nobackup/claude_sim_build/soc_cov
# or, on an existing merged.dat:
python3 tools/verif/coverage_report.py --dat merged.dat \
    --waivers tools/verif/coverage_waivers.txt --out-md report.md --out-json report.json
```

- A point is the same point in every instance and testbench (the hierarchy is dropped) and is
  hit if **any** instance hit it; `<module>__<params>` specialisations fold into the base module.
- Line % = `v_line` + `v_branch`; toggle % = `v_toggle` (per bit, per direction). Never mixed.
- Triaged trees `rtl/soc`, `rtl/periph`, `rtl/npu`; informational `rtl/cpu`, `rtl/mem`, `rtl/gpu`;
  `tb/`, `sim/` and the behavioural SRAM models are excluded.
- `coverage_waivers.txt` lists points unreachable **by design** (category `b` only; a
  justification is mandatory; no pragma edits to RTL). Raw % stays visible beside the adjusted
  %, and a waiver that matches nothing is flagged.
- Line waivers are **content-anchored** (bead `xlc4`): `module | line | @"default: state_q <= S_IDLE;" | b | why`
  names the waived source line by its text (comments and spacing ignored), not its number, so an
  edit above it cannot un-waive it. Identical lines take `#k/N` (`@"default: ;"#2/3`); a bare
  anchor that matches several lines is an error. An anchor goes **stale** when the waived line is
  edited or removed, its module vanishes, or the count of identical lines changes; `--gate` then
  fails (check `stale-waiver`). `--check-waivers` runs the same resolution with no `.dat` (the
  per-PR QA job), `--migrate-waivers FILE` rewrites old `^L<n>\b` entries.
- Exit 0 at any coverage level (the gate is informational, see
  `Doc: tm:flow:soc-coverage-report`); exit 2 on a missing/malformed/empty `.dat`, a bad
  waiver file, or when nothing in the triaged trees was measured -- never a vacuous pass.
- Tests: `python3 -m pytest tb/tests/test_coverage_report.py tb/tests/test_coverage_waiver_anchors.py`.

## `check_struct_member_select.py`

Blocking source-idiom gate (bead `ainf`, `.github/workflows/qa-checks.yml`): fails on **any** bit,
part or element select taken directly on a struct member anywhere in `rtl/` (read or write). Copy
the member to a named signal and select from that (`logic [31:0] w; assign w = s.m;` then
`w[7:0]`). The Synlig frontend mis-elaborates the direct form, silently, depending on the struct
type (`Doc: cr:defect:synlig-struct-select-ainf`). There is no allow-list: `struct_member_select_baseline.txt`
must stay empty, and the checker fails if it is not.

```bash
python3 tools/verif/check_struct_member_select.py -v   # exit 0 clean, 1 on any site
```

`tools/verif/struct_select/run_oldnew.sh` is the matching evidence harness: old-vs-new RTL miter
equivalence (sv2v+yosys and yosys-slang) of every module the rewrite touched, with a negative
control per module.
