# cocotb Installation Guide

This guide is for a host without Nix. With Nix, use `nix develop` for the simulators (see `README.md`).

## Prerequisites

- Python 3.10+
- cocotb 1.8 or later, below 2.0. The benches use arguments that cocotb 2.0 removed.
- A Verilog/SystemVerilog simulator

## Step 1: cocotb Installation

Run from the repository root:

```bash
pip install -r requirements.txt cocotb-bus cocotbext-axi
```

## Step 2: Install a Simulator

You need one of the following simulators. Choose the easiest for your platform.

### Option A: Icarus Verilog (Easiest for Windows)

**Use for**: the counter example

#### Windows Installation

**Method 1: Chocolatey (Recommended)**

```bash
# If you have Chocolatey installed
choco install iverilog
```

**Method 2: Direct Download**

1. Download from: http://bleyer.org/icarus/
2. Run installer
3. Add to PATH: `C:\iverilog\bin`
4. Verify: `iverilog -v`

**Method 3: WSL**

```bash
# In WSL
sudo apt-get update
sudo apt-get install iverilog
```

#### Linux/WSL Installation

```bash
sudo apt-get update
sudo apt-get install iverilog
```

#### Verification

```bash
iverilog -v
```

### Option B: Verilator (Best Performance)

**Necessary for**: all project RTL. Use Verilator 5.x. The package of an older distribution can be too old.

#### Windows Installation (via WSL)

```bash
# In WSL
sudo apt-get update
sudo apt-get install verilator
```

#### Linux Installation

```bash
sudo apt-get update
sudo apt-get install verilator
```

#### Verification

```bash
verilator --version
```

### Option C: VCS or Xcelium

Setup for the licensed simulators: `Doc: um:flow:proprietary-sim`.

## Step 3: Verify Installation

### Quick Test

```bash
cd tb/cocotb/cpu

# With Icarus Verilog
make -f Makefile.example SIM=icarus

# With Verilator
make -f Makefile.example SIM=verilator

# Expected output:
# ✓ All 3 tests pass
# ✓ No errors
```

### What Success Looks Like

```text
test_counter_basic PASSED
test_counter_disable PASSED
test_counter_reset PASSED

Results:
========================================
  3 tests passed
  0 tests failed
  0 tests skipped
========================================
```

## Troubleshooting

### "cocotb not found"

```bash
pip install -r requirements.txt cocotb-bus
python -c "import cocotb; print(cocotb.__version__)"
```

### "iverilog not found"

```bash
# Windows: Install via Chocolatey or direct download
# Linux/WSL: sudo apt-get install iverilog
# Verify it's in PATH: which iverilog
```

### "verilator not found"

```bash
# Use WSL for Windows
# Linux: sudo apt-get install verilator
# macOS: brew install verilator
```

### "Permission denied" on Windows

```bash
# Run Git Bash or PowerShell as Administrator
# Or use WSL instead
```

### Simulation hangs

```bash
# Add timeout to test
@cocotb.test(timeout_time=1000, timeout_unit="us")
```

### Import errors

```bash
# Ensure you're in the right directory
cd tb/cocotb/cpu

# Check Python can find modules
python -c "import sys; print(sys.path)"
```

## Next Steps After Installation

1. **Verify cocotb works**:

   ```bash
   cd tb/cocotb/cpu
   make -f Makefile.example SIM=icarus
   ```

2. **Explore examples**:
   - Look at `test_example_counter.py` for basic cocotb structure
   - Look at `test_smoke_uvm.py` for the CPU smoke tests
   - Look at `test_isa_uvm.py` for the ISA tests

3. **Run the CPU smoke tests**:

   ```bash
   cd tb/cocotb/cpu
   make smoke_uvm
   ```

4. **Read documentation**:
   - `tb/cocotb/README.md` - Complete cocotb infrastructure guide
   - `Doc: ds:ch:verification-plan` - Verification strategy

## Recommended Setup for This Project

- **Linux and WSL**: use Nix and `nix develop`. Local results then match CI.
- **Windows**: use WSL. The native Icarus installation runs only the counter example.

## Quick Commands Reference

```bash
# Install cocotb (from the repository root)
pip install -r requirements.txt cocotb-bus cocotbext-axi

# Install Icarus (Linux/WSL)
sudo apt-get install iverilog

# Install Verilator (Linux/WSL)
sudo apt-get install verilator

# Install GTKWave (waveform viewer)
sudo apt-get install gtkwave  # Linux
choco install gtkwave          # Windows

# Test cocotb
cd tb/cocotb/cpu
make -f Makefile.example

# View waveforms
gtkwave dump.vcd
```

## Support

If you encounter issues:

1. Check this guide
2. Check `tb/cocotb/README.md`
3. Check cocotb docs: https://docs.cocotb.org/
4. Check simulator docs
