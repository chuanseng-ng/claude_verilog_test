# CDC check — `cdc_snitch` + `cdc_gate`

Static clock-domain-crossing (CDC) check for the SoC RTL, built on the
open-source
[`cdc_snitch`](https://github.com/BerkeleyLab/Bedrock/blob/master/build-tools/cdc_snitch.md)
tool from Berkeley Lab's Bedrock project, plus an in-repo post-processor that
turns its raw output into a usable gate.

**Status: real gate** (GH #95). Was parked/informational from the 2026-06-09
POC until the SoC actually became multi-clock (GH epic #90). Full POC history:
Doc: tm:flow:cdc-snitch-poc.

## How it works

```
sv2v (SystemVerilog -> Verilog-2005)
  -> yosys (flatten to gates/mem -> JSON)
  -> cdc_snitch.py   (classify every register)
  -> cdc_gate.py     (canonicalize domains, apply waivers, decide)
```

`cdc_snitch.py` classifies every register by whether its data-source clock
domains match its own clock:

| Category | Meaning |
| -------- | ------- |
| `OK1` | all inputs in the register's own domain (normal logic) |
| `CDC` | single-source crossing through trivial logic, marked `magic_cdc` (intentional) |
| `OKX` | single-source crossing, *not* marked (e.g. an input-sampling flop) |
| `BAD` | a register's data combines **multiple** clock domains |

### Why the raw `BAD` count is not the verdict

`cdc_snitch` has three structural blind spots on a design like this one:

1. **Every top-level input port is its own clock domain.** So an async reset
   port appears as a foreign "domain" on the reset pin of every flop it
   reaches.
2. **A clock-gate output is a different net from its source clock.** So
   `cpu_gated_clk` and `cpu_clk_i` look like two domains when they are one.
3. **A synchronous bus contributes one "domain" per bit.** A 12-bit address
   bus alone puts 12 domains into a register's input set.

None of these can be fixed with the `magic_cdc` attribute: that attribute only
promotes a **single**-source crossing from `OKX` to `CDC`. A multi-domain
register stays `BAD` regardless — from `cdc_snitch.py`'s own `check_bit()`:
*"doesn't matter if they claim CDC or not, it's still bad."*

On the 2026-08-02 baseline (first multi-clock run, main + GH #93):

```
OK1: 17009   CDC: 37   OKX: 464   BAD: 16233
```

…of which **15962 (98.3%) are pure modelling artifacts**.

### The netlist is the functional view

`run_cdc.sh` holds the ports in `cdc_config.yml` `functional_ties` at their
functional value (`scan_mode_i: 0`) before it analyses the netlist. The test
clock muxes, test reset muxes and DFT lock-up latches then fold away. A path
that exists only in pin scan mode is not a functional crossing. Pin scan mode
is checked separately by `make -C pnr dft-scan-check`. The tie does not cover
the TAP-requested scan mode, which flip-flops select.

### Guarded domains

`tck_i` is listed under `reset_domains`, so that the static TAP controls do not
report every flip-flop. `guarded_domains` limits that exclusion. A TCK
flip-flop may reach a functional flip-flop only if an entry names it
(`tap_scan`, `tap_rst_assert`, and the lone source of the crypto scan-mode
synchroniser stage `scan_s1_q`). A functional clock may reach a TCK flip-flop
only through a `magic_cdc` synchroniser. Any other crossing fails the gate, and
so does an entry that permits nothing. Limit: `cdc_snitch` does not follow the
data of a memory read, so a FIFO storage array is not covered.

### What `cdc_gate.py` does

1. **Canonicalizes** each source domain using [`cdc_config.yml`](cdc_config.yml)
   — clock aliases, reset ports, synchronous buses. These rules encode the same
   design facts that `pnr/constraints/phase5_soc_multiclock.sdc` already
   encodes for STA. They are deliberately *not* per-line waivers: they apply
   uniformly, and if the clock topology changes they stop matching and the gate
   re-opens.
2. **Re-decides**: a register is still `BAD` only if ≥2 distinct canonical
   domains remain.
3. **Waives** the residue those rules cannot express, from an explicit list.
   Each waiver needs an `id`, a `kind`, a `reason`, and a `ref`.
   - `kind: tool-limitation` — a correct, reviewed structure `cdc_snitch`
     cannot represent (a qualified async FIFO, a 2-phase handshake).
   - `kind: accepted-risk` — a real gap we knowingly carry. Must name a
     tracking bead, and is printed loudly on every run.
4. **Fails** on any unwaived `BAD`, **and** on any waiver that matched nothing.
   A stale waiver means the crossing it covered was renamed, removed, or is no
   longer being checked — all failures, not free passes.
5. **Requires** the synchronisers named in `required_synchronisers` (bead
   `pnfw`: the two I2C pad inputs): each must still match a register
   `cdc_snitch` classifies `CDC`. This is the positive check the BAD logic
   cannot give — a lone raw sample of an async pin classifies `OKX`, which never
   fails the gate. Negative control, run on a scratch copy only: bypassing the
   SCL synchroniser in `i2c_controller.sv` turned the gate red twice over — 64
   unwaived BAD registers (`PORT:i2c_scl_i+clk_i` on the bit engine's `tick_q`
   and friends) and the `i2c-scl-pad-sync` requirement.

## Usage

```bash
cd sim
make cdc                 # fetch tools (if needed) + run, informational
make cdc CDC_STRICT=1    # same, but exit non-zero if the GATE fails
```

Or drive the pieces directly:

```bash
tools/cdc/fetch_cdc_tools.sh               # cdc_snitch + sv2v (yosys assumed on PATH)
tools/cdc/fetch_cdc_tools.sh --with-yosys  # also download oss-cad-suite (~700 MB)

# re-run just the gate against an existing report (fast, no yosys needed)
tools/cdc/cdc_gate.py sim/build/cdc/soc_top_cdc.txt -v
```

Tools land in the git-ignored `sim/build/cdc/`; pinned versions are in
[`versions.env`](versions.env). Outputs:

| File | Contents |
| ---- | -------- |
| `sim/build/cdc/soc_top_cdc.txt` | raw `cdc_snitch` report |
| `sim/build/cdc/soc_top_cdc_gate.json` | machine-readable gate summary |

## Requirements

> **Use the pinned yosys.** The gate's verdict depends on it. `cdc_config.yml`'s
> `domain_aliases` are written against the net names the pinned yosys emits after
> `flatten`; a different build can name the same clock differently (0.33 leaves
> instance-local `u_gpu.clk` / `u_apb_dbg_cdc.m_clk_i` where the pinned 0.62
> resolves them to the top-level `clk_i` / `cpu_clk_i`). With a mismatched yosys
> the aliases miss and thousands of same-domain registers are reported as
> cross-domain — a failure that reads like a design bug but is a tool-version bug.
> `run_cdc.sh` prints the version in use and warns when it is not the pinned one.

- `yosys` — **the version pinned in [`versions.env`](versions.env)**, obtained via
  `fetch_cdc_tools.sh --with-yosys`. A system/distro yosys will run, but its
  result is not comparable and must not be used to gate.
- `python3` with **PyYAML** (`python3 -m pip install --user pyyaml`)
- `sv2v` (auto-fetched). Needed because oss-cad-suite's built-in `yosys -sv`
  reader can't parse this RTL's package-import-in-package, and its `slang`
  plugin rejects the (frozen) Phase 3 cache RTL's mixed blocking/non-blocking
  array writes. `sv2v` sidesteps both with zero RTL changes.

This flow runs in the **plain system shell**, not inside `nix develop` — the
sim devshell deliberately ships no Python interpreter and no yosys.

## Marking intentional crossings in RTL

Put `(* magic_cdc *)` on the synchroniser flop array itself. The attribute
survives `sv2v` and `yosys` flattening (verified: it reaches
`pnr/sky130/soc/soc_top_sv2v.v`). Two places carry it today, and every
synchroniser in the design is an instance of one of them:

- [`rtl/soc/cdc/cdc_sync.sv`](../../rtl/soc/cdc/cdc_sync.sv) — the
  generic N-stage data synchroniser
- [`rtl/soc/cdc/cdc_reset_sync.sv`](../../rtl/soc/cdc/cdc_reset_sync.sv) — the
  reset synchroniser chain

**Do not remove those attributes.** Prefer instantiating these primitives over
hand-rolling a synchroniser — you get the marking, the elaboration guards, and
the STA hooks for free.

## What the gate does and does not prove

It **does** prove that every register combining two real clock domains is
either passing through a marked synchroniser or is explicitly waived with a
written justification. It caught a genuine unsynchronised chip-boundary
crossing that no simulation suite could see.

It **does not** model metastability, does not check synchroniser *depth*
against an MTBF target, and does not verify that a qualified crossing's
handshake protocol is actually correct — that is the directed cocotb suites'
job (`async_axi_fifo`, `apb_cdc_bridge`, `soc_multiclock`) and STA's
(`set_max_delay` between the two clock domains in `phase5_soc_multiclock_check.sdc`).
