# cocotb Testbench Infrastructure

cocotb-based verification environment for RV32I CPU and GPU RTL.

## Overview

This directory contains the cocotb testbench infrastructure for verifying the CPU and GPU RTL implementations. cocotb allows writing testbenches in Python while simulating Verilog/SystemVerilog RTL.

**Current status**: the benches cover the CPU, the caches, the GPU and the full SoC. The SoC regression runs in CI.

## Directory Structure

```text
tb/cocotb/
├── bfm/        # AXI4, AXI4-Lite, APB3 and APB4 masters, I2C slave
├── common/     # Clock and reset helpers, coverage, scoreboard, simulator portability
├── cpu/        # CPU suites: smoke, ISA, hazards, interrupts, debug, random, stress
│   └── legacy/ # Archived Phase 1 tests
├── gpu/        # GPU suites: units, kernels, divergence, CPU-GPU handoff
├── mem/        # I-cache, D-cache and cache arbiter suites
├── soc/        # Fabric, peripherals, NPU, PMU, PLL, CDC, DFT, MBIST and firmware suites
├── INSTALL.md  # Installation without Nix
└── README.md   # This file
```

## Quick Start

The Nix shell gives the pinned Verilator. The Python packages come from pip.

```bash
pip install -r requirements.txt cocotb-bus cocotbext-axi
```

Run these commands from the repository root:

```bash
# CPU
nix develop --command make -C tb/cocotb/cpu smoke_uvm     # short CPU check
nix develop --command make -C tb/cocotb/cpu phase2_all    # all directed CPU suites

# Caches and GPU
nix develop --command make -C sim phase3_all              # cache suites
nix develop --command make -C sim gpu_all                 # GPU suites

# SoC
nix develop --command make -C tb/cocotb/soc soc_boot      # one suite
nix develop --command make -C tb/cocotb/soc soc_all_ci    # the CI regression, long
```

`make -C tb/cocotb/cpu usage` lists the CPU targets. The targets for DFT and CDC are in `Doc: um:guide:quick-start`.

The SoC job in CI splits the 66 suites into shards. It fails when a suite fails, or when fewer than 1,087 tests pass.

To test only the cocotb installation, run the counter example. It needs no project RTL:

```bash
cd tb/cocotb/cpu
make -f Makefile.example SIM=icarus
```

## Bus Functional Models (BFMs)

### AXI4-Lite Master

Initiates read/write transactions on AXI4-Lite bus.

**Usage:**

```python
from tb.cocotb.bfm.axi4lite_master import AXI4LiteMaster

# Initialize
axi = AXI4LiteMaster(dut, "axi_", dut.clk, dut.rst_n)

# Write transaction
resp = await axi.write(addr=0x1000, data=0xDEADBEEF)
assert resp == 0, "Write failed"  # 0 = OKAY

# Read transaction
data, resp = await axi.read(addr=0x1000)
assert data == 0xDEADBEEF
```

**Signals expected** (prefix with `name` parameter):

- Write address: `awvalid`, `awready`, `awaddr`, `awprot`
- Write data: `wvalid`, `wready`, `wdata`, `wstrb`
- Write response: `bvalid`, `bready`, `bresp`
- Read address: `arvalid`, `arready`, `araddr`, `arprot`
- Read data: `rvalid`, `rready`, `rdata`, `rresp`

### APB3 Master

Accesses APB3 slave devices (debug interface, peripherals).

**Usage:**

```python
from tb.cocotb.bfm.apb3_master import APB3Master, APB3DebugInterface

# Initialize
apb = APB3Master(dut, "apb_", dut.clk, dut.rst_n)

# Write transaction
success = await apb.write(addr=0x100, data=0x12345678)

# Read transaction
data, success = await apb.read(addr=0x100)
```

**Debug Interface Helper:**

```python
# High-level debug interface
debug = APB3DebugInterface(apb)

# Halt CPU
await debug.halt_cpu()

# Read/write registers
await debug.write_gpr(1, 42)  # x1 = 42
value = await debug.read_gpr(1)

# Set breakpoint
await debug.set_breakpoint(0, addr=0x1000, enable=True)

# Resume CPU
await debug.resume_cpu()
```

## Scoreboard

Compares RTL behavior against Python reference model.

**Usage:**

```python
from tb.cocotb.common.scoreboard import CPUScoreboard
from tb.models.rv32i_model import RV32IModel

# Initialize
ref_model = RV32IModel()
scoreboard = CPUScoreboard(ref_model, log)

# Check each committed instruction
rtl_commit = {
    'pc': int(dut.commit_pc.value),
    'insn': int(dut.commit_insn.value),
    'rd': int(dut.commit_rd.value),
    'rd_value': int(dut.commit_rd_data.value),
}

scoreboard.check_commit(rtl_commit)

# Generate final report
passed = scoreboard.report()
assert passed, "Scoreboard detected mismatches"
```

## Common Utilities

### Clock and Reset

```python
from tb.cocotb.common.clock_reset import setup_clock, reset_dut, wait_cycles

# Setup 100MHz clock
await setup_clock(dut, clock_period_ns=10)

# Apply reset (10 cycles)
await reset_dut(dut, duration_cycles=10)

# Wait 100 cycles
await wait_cycles(dut, 100)

# Wait for signal
await wait_for_signal(dut, "commit_valid", 1, timeout_cycles=1000)
```

## Writing Tests

### Basic Test Structure

```python
import cocotb
from cocotb.triggers import RisingEdge
from tb.cocotb.common.clock_reset import setup_clock, reset_dut

@cocotb.test()
async def my_test(dut):
    """Test description."""
    log = cocotb.logging.getLogger("my_test")

    # Setup
    await setup_clock(dut)
    await reset_dut(dut)

    # Test body
    log.info("Test starting")

    # ... test code ...

    # Assertions
    assert condition, "Error message"

    log.info("Test completed")
```

### Using Reference Model

```python
from tb.models.rv32i_model import RV32IModel

@cocotb.test()
async def test_with_model(dut):
    # Initialize model
    ref_model = RV32IModel()

    # Load program
    ref_model.load_program({
        0x0000: 0x00000093,  # addi x1, x0, 0
        0x0004: 0x00100113,  # addi x2, x0, 1
    })

    # Execute and compare
    for _ in range(2):
        # Wait for commit
        while not dut.commit_valid.value:
            await RisingEdge(dut.clk)

        # Get RTL state
        rtl_pc = int(dut.commit_pc.value)
        rtl_insn = int(dut.commit_insn.value)

        # Step reference model
        ref_result = ref_model.step(rtl_insn)

        # Compare
        assert ref_result['pc'] == rtl_pc
```

## Simulation Options

### Verilator (default)

```bash
make SIM=verilator WAVES=1
```

The project supports Verilator 5.x. The Nix shell pins the version that CI uses.

### Icarus Verilog

```bash
make -f Makefile.example SIM=icarus
```

Use Icarus for the counter example only.

### VCS and Xcelium

Setup and portability rules: `Doc: um:flow:proprietary-sim`.

### Running in WSL (Windows)

```bash
# From Windows PowerShell/CMD
wsl bash -c "cd /mnt/c/Users/.../claude_verilog_test/tb/cocotb/cpu && make"
```

## Waveform Viewing

### Generate Waveforms

```bash
# Icarus generates .vcd
make SIM=icarus

# Verilator generates .fst (with WAVES=1)
make SIM=verilator WAVES=1
```

### View Waveforms

**GTKWave** (recommended):

```bash
# Install
# Windows: Download from https://sourceforge.net/projects/gtkwave/
# Linux: sudo apt-get install gtkwave

# View
gtkwave dump.vcd
```

## Integration with Reference Models

The cocotb testbenches integrate with Python reference models:

```text
┌─────────────┐
│ RTL (DUT)   │
│  - CPU Core │
│  - Signals  │
└──────┬──────┘
       │
       │ Commits
       │
┌──────▼──────┐      ┌──────────────────┐
│ cocotb TB   │◄────►│ Python Ref Model │
│  - Monitor  │      │  - RV32IModel    │
│  - BFMs     │      │  - Execute insns │
└──────┬──────┘      └──────────────────┘
       │                      │
       │                      │
       └──────►Scoreboard◄────┘
                Compare &
                 Report
```

## Verification Strategy (Per Doc: ds:ch:verification-plan)

| Area | Directory | Main content |
| :--- | :-------- | :----------- |
| CPU | `cpu/` | All instructions, hazards, interrupts, debug, random programs against the reference model |
| Caches | `mem/` | Hits, misses, write-back, FENCE.I, arbitration |
| GPU | `gpu/` | Units, kernels, divergence, random kernels, interrupt handoff to the CPU |
| SoC | `soc/` | Fabric, each peripheral, firmware on the full SoC, clock ratios, reset, power sequences |
| DFT | `soc/` | JTAG TAP, scan control, memory self-test with injected faults |

## Troubleshooting

### cocotb not found

```bash
pip install -r requirements.txt cocotb-bus   # cocotb must stay below 2.0
```

### Simulator not found

```bash
# Check simulator is in PATH
which iverilog  # or verilator

# The Nix shell has both
nix develop
```

### Import errors in tests

```bash
# Ensure project root is in PYTHONPATH
export PYTHONPATH=$PYTHONPATH:/path/to/claude_verilog_test
```

### Test timeout

```bash
# Increase timeout in test
@cocotb.test(timeout_time=1000, timeout_unit="us")
```

## References

- cocotb documentation: https://docs.cocotb.org/
- Doc: ds:ch:verification-plan: Complete verification strategy
- Doc: ds:ch:reference-model: Python model API
- Doc: ds:ch:phase1-architecture: CPU RTL requirements
