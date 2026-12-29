# RV32I RISC-V Microprocessor and GPU-Lite SoC

[![QA Checks](https://github.com/chuanseng-ng/claude_verilog_test/actions/workflows/qa-checks.yml/badge.svg)](https://github.com/chuanseng-ng/claude_verilog_test/actions/workflows/qa-checks.yml)
[![Tests](https://github.com/chuanseng-ng/claude_verilog_test/actions/workflows/tests.yml/badge.svg)](https://github.com/chuanseng-ng/claude_verilog_test/actions/workflows/tests.yml)

A complete SoC in SystemVerilog: a pipelined RISC-V CPU with L1 caches, a SIMT compute engine, crypto and
neural-network accelerators, and a full set of peripherals. The repository also holds the reference models, the tests,
the physical design flows down to GDS, and the documentation.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/project-status-dark.svg">
  <img alt="Project status. Phases 0 to 7 are complete. The DFT and FPGA tracks are in progress." src="docs/assets/project-status-light.svg">
</picture>

**Contents:** [Architecture](#architecture) · [Status](#status) · [Physical design](#physical-design) ·
[Verification](#verification) · [Design for test](#design-for-test) · [FPGA](#fpga-prototype) ·
[Quick start](#quick-start) · [Repository map](#repository-map) · [Documentation](#documentation) ·
[Contributing](#contributing)

## Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/soc-architecture-dark.svg">
  <img alt="SoC block diagram. The CPU, the GPU and the DMA engine are masters of an AXI4 crossbar, which leads to the boot ROM, the SRAM and 14 APB slots." src="docs/assets/soc-architecture-light.svg">
</picture>

| Block | Main facts |
| :---- | :--------- |
| CPU | RV32I + Zicsr, machine mode, 5-stage in-order pipeline, two 4 KB direct-mapped L1 caches, APB3 debug port with 2 breakpoints |
| GPU-lite | One compute unit, 8 lanes, up to 8 warps, 16 KB shared memory |
| Fabric | AXI4 crossbar with 4 masters and 3 slaves, AXI4-Lite interconnect, APB bridge |
| Accelerators | AES-128 and SHA-256 block, INT8 4×4 NPU with a 4 KB weight SRAM |
| Peripherals | UART, SPI, timer, interrupt controller, GPIO, PWM, watchdog, TRNG, I2C, DMA |
| Clocks and power | Separate CPU and core clocks, two PLL register blocks, PMU that sequences the CPU and GPU domains |

<details>
<summary><b>Address map and interrupt lines</b></summary>

| Address | Block | IRQ bit |
| :------ | :---- | :------ |
| `0x0000_1000` | Boot ROM | |
| `0x0000_2000` | SRAM | |
| `0x2000_1000` | GPU control | 4 |
| `0x2000_2000` | UART | 0 |
| `0x2000_3000` | SPI | 1 |
| `0x2000_4000` | Timer | Direct to the CPU (bit 2 is tied to 0) |
| `0x2000_5000` | DMA control | 3 |
| `0x2000_6000` | Interrupt controller | |
| `0x2000_7000` | PLL | |
| `0x2000_8000` | PMU | |
| `0x2000_9000` | PLL2 (CPU clock) | |
| `0x2000_A000` | GPIO | 5 |
| `0x2000_B000` | PWM | 6 |
| `0x2000_C000` | Watchdog | 7 |
| `0x2000_D000` | TRNG | 8 |
| `0x2000_E000` | I2C | 9 |
| `0x2000_F000` | AES-128 and SHA-256 | 10 |
| `0x2001_0000` | NPU | 11 |

The registers of each block: `Doc: ds:mm:memory-map`.

</details>

## Status

| Phase | State | Date | Result |
| :---- | :---- | :--- | :----- |
| 0 Specifications and reference models | ✅ Done | 2026-01-18 | CPU, GPU and memory models in Python |
| 1 Single-cycle RV32I CPU | ✅ Done | 2026-02-13 | Archived in `micro_p/` |
| 2 Pipelined CPU with interrupts | ✅ Done | 2026-03-08 | 40 MHz target on Sky130, not signed off (the earlier 75 MHz used a wrong SRAM delay, corrected 2026-12-29) |
| 3 L1 caches | ✅ Done | 2026-05-21 | I-cache and D-cache, 4 KB each |
| 4 GPU-lite engine | ✅ Done | 2026-05-27 | All GPU tests pass |
| 5 SoC integration | ✅ Done | 2026-06-24 | Firmware boots on the full SoC in simulation |
| 6 Peripherals, crypto, NPU | ✅ Done | 2026-10-05 | Six IP blocks and the NPU, on APB |
| 7 Mixed-signal PLL | ✅ Done | 2026-06-20 | Sky130 and ASAP7 variants, SoC integration |
| Design for test | 🚧 In progress | | Scan, MBIST and JTAG work. The coverage gate is open. |
| FPGA prototype | 🚧 In progress | | The Vivado build meets timing at the board clocks. Nothing has run on hardware. |

**Read these limits before you quote a result:**

- **Sky130 is the only node with real DRC and LVS.** The latest SoC harden does not close setup timing at two slow corners.
- **Every ASAP7 frequency, power and area figure is unvalidated.** The CPU and GPU views come from a frontend that
  produced wrong logic, and the power grid was empty. The re-harden waits for a host with more memory.
- **The Sky130 SoC results from before 2026-10-11 wrapped a faulty CPU macro.** The macro was hardened again with a
  different frontend. This README does not repeat the older numbers.

The full list is in the Technical Manual (`Doc: tm:ch:standing-caveats`). The record of each phase is in
`Doc: cr:status:phase-history`.

## Physical design

```mermaid
flowchart LR
    RTL["SystemVerilog<br/>RTL"] --> SV2V["sv2v"] --> YOSYS["Yosys<br/>synthesis"] --> SCAN["Scan<br/>insertion"]
    SCAN --> PNR["OpenROAD<br/>place and route"] --> GDS["GDS"]
    PNR --> STA["OpenSTA<br/>9 corners"]
    GDS --> LVS["Netgen<br/>LVS"]
    GDS --> DRC["Magic<br/>DRC"]
```

Latest Sky130 SoC harden, `RUN_2026-11-28_02-25-03`, at a 40 MHz target:

| Check | Result |
| :---- | :----- |
| Setup | ❌ Fails at max_ss (−0.376 ns) and nom_ss (−0.125 ns). ✅ Meets at the other 7 corners. |
| Hold | ✅ Meets at all 9 corners, worst +0.228 ns |
| LVS (Netgen) | ✅ 0 errors |
| Routing DRC | ✅ 0 |
| Magic DRC | ⚠️ 11,022 reports, under the SRAM macro waiver |
| KLayout DRC | ⚠️ Not part of this result |
| Antenna | ⚠️ 236 nets, 290 pins |
| Power and utilisation | 100.7 mW, 46.73 % |

The nine corners are nine labels on one SRAM timing model, because the SRAM macro has typical-corner data only.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/sky130-setup-slack-dark.svg">
  <img alt="Worst setup slack at max_ss: +0.134 ns on Oct 25, +0.002 on Oct 26, -0.153 on Oct 27, -0.055 on Oct 28 and -0.376 on Nov 28." src="docs/assets/sky130-setup-slack-light.svg">
</picture>

The RTL and the placement also changed between most of these runs, so the chart shows the history and not the cost of one
change. The worst paths of the latest run are in the memory self-test logic. A higher repair margin is the proposed next
step, and it has not been run. Detail: `Doc: tm:ch:dft-architecture`.

| Node | Use | Physical checks |
| :--- | :-- | :-------------- |
| Sky130 | Main target | Magic DRC, KLayout DRC, Netgen LVS |
| ASAP7 | Predictive 7 nm study | None. Figures are unvalidated. |
| FreePDK45 | Predictive 45 nm study, dormant | None |

## Verification

```mermaid
flowchart LR
    SPEC["157 requirements<br/>Design Specification"] --> MODELS["Python<br/>reference models"]
    SPEC --> RTL["RTL"]
    MODELS --> BENCH["cocotb and pyuvm<br/>test benches"]
    RTL --> BENCH
    RTL --> STATIC["Static checks<br/>elaboration, CDC, UPF, filelists"]
    RTL --> FORMAL["Formal equivalence<br/>sv2v output against RTL"]
    RTL --> GLS["Gate-level simulation<br/>netlist against RTL"]
    BENCH --> CI["CI gates"]
    STATIC --> CI
```

| Layer | Size |
| :---- | :--- |
| CPU, GPU and memory model tests | 86 tests |
| All Python tests in `tb/tests` | more than 1,850 tests |
| SoC regression in CI | 66 suites, and the job fails below 1,087 passed tests |
| Traced requirements | 157, each with a check, a test or a review |

The strategy for each block: `Doc: ds:ch:verification-strategy`.

## Design for test

```mermaid
flowchart LR
    TAP["JTAG TAP<br/>done"] --> MBIST["Memory self-test<br/>done"] --> SCAN["Scan insertion<br/>done"]
    SCAN --> REPLAY["Chain test and<br/>capture replay<br/>done on the new netlist"]
    REPLAY --> ATPG["ATPG on the<br/>new netlist<br/>open"] --> DELAY["Delay faults and<br/>CPU macro ATPG<br/>open"]
```

- The SoC fabric has 19,145 scan flops in 6 chains. The CPU macro has 2 more chains.
- All 12 SRAM macros have a self-test collar. The TAP starts the self-test.
- The stuck-at coverage gate is 99.0 % test coverage. ATPG on the earlier netlist reported 99.96 %, but an audit of the
  faults that it called untestable lowers the estimate to **98.97 %** (98.78 % to 99.14 %). The gate stays **open**.
- A correction of the ATPG model should raise the estimate to about 99.49 %. No ATPG run has measured this yet.
- The SRAM observe flops are newer than the latest harden, so no netlist result includes them.

Detail: `Doc: tm:ch:dft-architecture`.

## FPGA prototype

The target board is the Digilent Nexys Video (Artix-7 XC7A200T). The top level, the constraints, the build flow and a
UART bootloader are in [`fpga/nexys_video/`](fpga/nexys_video/). **No result here comes from hardware.**

| Full SoC with GPU in Vivado | Estimated maximum | Board clock |
| :-------------------------- | :---------------- | :---------- |
| System clock | about 74 MHz | 50 MHz |
| CPU clock | about 98 MHz | 75 MHz |
| LUT | 40,586 (30.3 %) | |
| Flip-flops | 17,988 | |
| Block RAM tiles / DSP | 28 / 26 | |

The estimates and the resource counts come from a frequency experiment, which had a hold violation of −0.112 ns at 8
endpoints. The later board build met setup and hold at the board clocks. Detail: `Doc: tm:dec:fpga-board-selection`.

## Quick start

You need Python 3.10 or later for the models, and [Nix](https://nixos.org/download/) for the pinned simulation tools.

```bash
# 1. Reference models: no EDA tools necessary
pip install -r requirements.txt
cd tb/tests && pytest -v test_rv32i_model.py test_gpu_model.py test_memory_model.py
cd ../..

# 2. Set up the clone, then prove that the setup took effect
make setup
make verify-tooling

# 3. RTL simulation with the pinned Verilator
nix develop --command make -C tb/cocotb/soc soc_boot        # boot firmware on the SoC
nix develop --command make -C tb/cocotb/soc soc_all_ci      # full SoC regression, long

# 4. Physical design: also needs a LibreLane install and the Sky130 PDK
make -C pnr librelane-sky130-soc

# 5. Documentation: needs LuaLaTeX
python tools/docs/build_books.py
```

Commands for each phase: `Doc: um:guide:quick-start`.

## Repository map

| Path | Content |
| :--- | :------ |
| [`rtl/`](rtl/) | CPU, GPU, caches, peripherals, NPU, SoC fabric, DFT, FPGA memories |
| [`tb/`](tb/README.md) | Reference models, pytest suites, [cocotb benches](tb/cocotb/README.md) |
| [`sim/`](sim/) | Verilator simulation Makefile |
| [`pnr/`](pnr/README.md) | Physical design flows for Sky130, ASAP7 and FreePDK45 |
| [`dft/`](dft/), [`tools/dft/`](tools/dft/) | Tessent evaluation flows, scan checks and ATPG |
| [`fpga/`](fpga/) | Nexys Video build |
| [`analog/`](analog/) | PLL circuits, simulation and layout |
| [`hls/`](hls/) | High-level synthesis experiments |
| [`sw/`](sw/) | Boot loader, drivers and benchmarks |
| [`tools/`](tools/) | [Checks](tools/verif/README.md), document tools, EDA wrappers, setup |
| [`docs/`](docs/README.md) | The four books and the README figures |

## Documentation

```mermaid
flowchart TB
    README["README.md<br/>start here"] --> AGENTS["AGENTS.md<br/>rules for contributors"]
    README --> BOOKS["docs/manual/<br/>four LaTeX books"]
    BOOKS --> DS["Design Specification<br/>what the design must do"]
    BOOKS --> TM["Technical Manual<br/>how it works, results, caveats"]
    BOOKS --> UM["User Manual<br/>how to use the project"]
    BOOKS --> CR["Changes record<br/>history"]
```

A reference such as `Doc: ds:mm:memory-map` is a label in one of the books. To find it, search
[`docs/manual/common/labels.tsv`](docs/manual/common/labels.tsv). To build the PDFs, see [`docs/README.md`](docs/README.md).

| Topic | Label |
| :---- | :---- |
| Roadmap and phase status | `cr:status:roadmap`, `cr:status:phase-status` |
| Interface signals | `ds:ch:rtl-definition` |
| Memory map and registers | `ds:mm:memory-map` |
| CPU pipeline and caches | `ds:ch:phase2-architecture`, `ds:ch:phase3-architecture` |
| GPU architecture | `ds:ch:phase4-gpu-architecture` |
| Phase 6 blocks | `ds:ch:phase6-ip-expansion-plan` |
| Supported instructions | `um:guide:supported-instructions` |
| Debug interface | `um:guide:debug-interface` |
| Verification plan | `ds:ch:verification-plan` |
| Sky130 DRC and LVS | `tm:pd:sky130-real-drc-lvs` |
| Known tool defects and caveats | `tm:ch:standing-caveats` |
| FPGA feasibility and board choice | `tm:dec:fpga-stage0-evaluation`, `tm:dec:fpga-board-selection` |
| Coding guidelines | `um:guide:coding-guidelines` |

## Contributing

Read [`AGENTS.md`](AGENTS.md) first. In short:

1. Work on a branch and open a pull request. A person approves each merge.
2. Write the test before the fix, and compare RTL with the reference models.
3. Run the checks of `AGENTS.md` section 5 that apply to your change.
4. Update the books when behaviour changes.

The figures in this README come from [`tools/docs/gen_readme_figures.py`](tools/docs/gen_readme_figures.py). Edit that
script and run it. Do not edit the SVG files.

## License

This project is for educational and testing purposes.
