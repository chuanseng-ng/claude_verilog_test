# Functional fault grading

Grades stuck-at faults with functional pin tests on a flat gate netlist. A fault counts only when a chip output
has a known value that differs from the known good value.

1. `flatten_netlist.py` (in `../atpg`) joins the CPU macro into the SoC netlist.
2. `model.py --netlist flat.v --liberty sky130...lib --faults faults.json --out m`
3. `g++ -O3 -march=native -std=c++17 -Im fsim.cpp -o fsim`
4. `jtag_stim.py tap.stim` (add `--no-tap --core-wait N --cpu-wait N` for the MBIST runs)
5. `fsim m/model.txt tap.stim ids.txt result [jobs]`
6. `grade.py report faults.json result ...`
7. `xcheck_iverilog.py` repeats a sample of the verdicts in Icarus Verilog.

`fsim` simulates 255 faults and the good machine per batch, three-valued, with zero gate delay. Flops, latches and
SRAM words start unknown. All clocks come from the stimulus, so the system clock is the reference clock (no PLL).
