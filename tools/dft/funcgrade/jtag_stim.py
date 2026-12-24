#!/usr/bin/env python3
"""Write the pin stimulus of the JTAG functional test for fsim, and decode the good machine's TDO.

usage: jtag_stim.py OUT [--tck-half N] [--core-wait N] [--cpu-wait N] [--no-tap]

One line per step: the strobe flag, then the inputs that change. The clocks run freely; TCK is a tester clock
of its own period. Outputs are strobed once per TCK cycle, before the rising edge. Only chip pins are used.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

IDCODE = 0x15C01001
OP_IDCODE, OP_SCAN_SEL, OP_SCAN, OP_SCAN_RST, OP_MB_CTL, OP_MB_ST = 1, 3, 4, 5, 6, 7
MB_CTL_LEN, MB_ST_LEN = 29, 140
IDLE_INPUTS = {
    "clk_i": 0,
    "cpu_clk_i": 0,
    "rst_n_i": 0,
    "cpu_rst_n_i": 0,
    "tck_i": 0,
    "tms_i": 1,
    "tdi_i": 0,
    "trst_ni": 0,
    "scan_mode_i": 0,
    "scan_en_i": 0,
    "scan_rst_ni": 1,
    "scan_clk_i": 0,
    "apb_psel_i": 0,
    "apb_penable_i": 0,
    "apb_pwrite_i": 0,
    "uart_rx_i": 1,
    "spi_miso_i": 0,
    "i2c_scl_i": 1,
    "i2c_sda_i": 1,
    **{f"apb_paddr_i[{i}]": 0 for i in range(12)},
    **{f"apb_pwdata_i[{i}]": 0 for i in range(32)},
    **{f"gpio_in_i[{i}]": 0 for i in range(32)},
    **{f"scan_in_i[{i}]": 0 for i in range(8)},
}


def ctl_word(run: int = 1, dom_core: int = 1, dom_cpu: int = 0, **cfg: int) -> int:
    """MBIST_CTRL word; the field layout of tb/cocotb/soc/mbist_golden.py."""
    shifts = {"alg": 0, "bg_sweep": 3, "bg_sel": 4, "pause_mant": 7, "pause_exp": 15}
    shifts |= {"mask_sel": 18, "rd_sel": 22}
    word = sum(cfg.get(k, 2 if k == "alg" else 0) << s for k, s in shifts.items())
    return run | (word << 1) | (dom_core << 27) | (dom_cpu << 28)


class Stim:
    """Tester timeline: one time unit per step, system clock edges every two units."""

    def __init__(self, tck_half: int = 7) -> None:
        self.tck_half = tck_half
        self.lines: list[str] = []
        self.now = dict(IDLE_INPUTS)
        self.t = 0
        self.reads: list[dict[str, object]] = []
        self.cpu = False  # the CPU domain is clocked and out of reset only where a test needs it
        self.emit(IDLE_INPUTS)

    def emit(self, values: dict[str, int], strobe: int = 0) -> None:
        self.lines.append(" ".join([str(strobe)] + [f"{k} {v}" for k, v in values.items()]))
        self.now.update(values)

    def pins(self, **values: int) -> None:
        changed = {k: v for k, v in values.items() if self.now[k] != v}
        if changed:
            self.emit(changed)

    def run(self, units: int) -> None:
        for _ in range(units):
            self.t += 1
            if self.t % 2 == 0:
                level = 1 - self.now["clk_i"]
                self.emit({"clk_i": level, "cpu_clk_i": level} if self.cpu else {"clk_i": level})

    def tck(self, tms: int, tdi: int = 0) -> int:
        """One TCK cycle. Returns the index of its strobe."""
        self.pins(tms_i=tms, tdi_i=tdi)
        self.run(self.tck_half)
        self.emit({}, strobe=1)
        index = len(self.lines) - 1
        self.pins(tck_i=1)
        self.run(self.tck_half)
        self.pins(tck_i=0)
        return index

    def walk(self, tms: list[int]) -> None:
        for bit in tms:
            self.tck(bit)

    def tlr(self) -> None:
        self.walk([1, 1, 1, 1, 1, 0])

    def shift(self, value: int, n: int, ir: bool, label: str, pause: int = 0, expect: int | None = None) -> None:
        """RTI -> Capture -> n shifts -> Update -> RTI. `pause` > 0 leaves through Pause and Exit2 there."""
        self.walk([1, 1, 0, 0] if ir else [1, 0, 0])
        strobes = []
        for i in range(n):
            last = i == n - 1
            paused = i + 1 == pause and not last
            strobes.append(self.tck(int(last or paused), (value >> i) & 1))
            if paused:
                self.walk([0, 0, 0, 1, 0])
        self.walk([1, 0])
        self.reads.append({"label": label, "n": n, "strobes": strobes, "value": value, "expect": expect})

    def ir(self, op: int, **kw: int) -> None:
        self.shift(op, 4, True, f"ir{op}", expect=1, **kw)

    def dr(self, value: int, n: int, label: str, **kw: int) -> None:
        self.shift(value, n, False, label, **kw)


def reset(s: Stim) -> None:
    s.pins(trst_ni=0, rst_n_i=0, cpu_rst_n_i=0, tms_i=1)
    cpu, s.cpu = s.cpu, True  # the CPU domain sees its reset with a running clock
    s.run(40)
    s.pins(rst_n_i=1, cpu_rst_n_i=int(cpu))
    s.run(20)
    s.cpu = cpu
    s.pins(trst_ni=1)
    s.run(8)
    s.tlr()


def tap_part(s: Stim, rng: random.Random) -> None:
    """TAP state walk, BYPASS, IDCODE and every test data register except MBIST runs."""
    reset(s)
    s.dr(0, 32, "idcode_reset", expect=IDCODE)
    s.ir(OP_IDCODE)
    marker = rng.getrandbits(40)
    s.dr(marker, 72, "idcode_through", expect=IDCODE | ((marker << 32) & ((1 << 72) - 1)))
    s.dr(0, 32, "idcode_pause", pause=11, expect=IDCODE)
    for op in (0, 2, 8, 9, 10, 11, 12, 13, 14, 15):
        s.ir(op)
        word = rng.getrandbits(24)
        s.dr(word, 24, f"bypass{op}", expect=(word << 1) & 0xFFFFFF)
        s.dr(word ^ 0xFFFFFF, 24, f"bypass{op}n", pause=7)
    s.ir(15, pause=2)
    for values, op, n in (((0, 1, 2, 4, 7, 3, 5, 6, 0), OP_SCAN_SEL, 3), ((0, 1, 0, 1, 0), OP_SCAN_RST, 1)):
        s.ir(op)
        for v in values:
            s.dr(v, n, f"tdr{op}")
            s.dr(v, n, f"tdr{op}_rb", expect=v)
    s.ir(OP_MB_ST)
    s.dr(0, MB_ST_LEN + 8, "status_idle")
    full = (1 << MB_CTL_LEN) - 1
    words = [1 << i for i in range(MB_CTL_LEN)] + [full ^ (1 << i) for i in range(MB_CTL_LEN)]
    words += [rng.getrandbits(MB_CTL_LEN) for _ in range(24)] + [full, 0]
    s.ir(OP_MB_CTL)
    for k, w in enumerate(words):
        s.dr(w, MB_CTL_LEN, f"ctl{k}")
        if k % 4 == 3:
            s.dr(w, MB_CTL_LEN, f"ctl{k}_rb", expect=w)
            s.ir(OP_MB_ST)
            s.dr(rng.getrandbits(MB_ST_LEN), MB_ST_LEN, f"st{k}")
            s.ir(OP_MB_CTL)
    s.dr(0, MB_CTL_LEN, "ctl_stop")
    s.tlr()
    for _ in range(300):
        s.tck(int(rng.random() < 0.45), rng.getrandbits(1))
    s.tlr()
    s.ir(OP_SCAN)
    s.dr(0b10110, 8, "scan_stub")
    s.walk([1, 1, 1, 1, 1, 0])


def mbist_run(s: Stim, label: str, word: int, wait: int, polls: int = 2) -> None:
    s.ir(OP_MB_CTL)
    s.dr(word, MB_CTL_LEN, f"{label}_start")
    s.ir(OP_MB_ST)
    for k in range(polls):
        s.run(wait // polls)
        s.dr(0, MB_ST_LEN, f"{label}_st{k}")
    s.ir(OP_MB_CTL)
    s.dr(word & ~1, MB_CTL_LEN, f"{label}_stop")
    s.run(40)


def mbist_part(s: Stim, core_wait: int, cpu_wait: int) -> None:
    reset(s)
    mbist_run(s, "core", ctl_word(dom_core=1, dom_cpu=0), core_wait, 4)
    s.cpu = True
    reset(s)
    mbist_run(s, "cpu", ctl_word(dom_core=0, dom_cpu=1), cpu_wait, 4)
    mbist_run(s, "both", ctl_word(dom_core=1, dom_cpu=1, bg_sel=5, mask_sel=9, rd_sel=1), cpu_wait, 2)
    s.ir(OP_MB_ST)
    s.dr(0, MB_ST_LEN, "final_st")


def decode(reads: list[dict[str, object]], good: Path) -> list[dict[str, object]]:
    """Attach the good machine's TDO string (LSB first, x where unknown) to every register scan."""
    lines = good.read_text().splitlines()
    col = lines[0].split().index("tdo_o")
    values = dict(line.split() for line in lines[1:])
    out = []
    for r in reads:
        bits = "".join(values[str(i)][col] for i in r["strobes"])  # type: ignore[attr-defined]
        word = None if "x" in bits else int(bits[::-1], 2)
        out.append({"label": r["label"], "n": r["n"], "got": word, "bits": bits, "expect": r["expect"]})
    return out


def build(tck_half: int, core_wait: int, cpu_wait: int, seed: int = 1, tap: bool = True) -> Stim:
    s = Stim(tck_half)
    if tap:
        tap_part(s, random.Random(seed))
    if core_wait or cpu_wait:
        mbist_part(s, core_wait, cpu_wait)
    return s


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--tck-half", type=int, default=7)
    ap.add_argument("--core-wait", type=int, default=0, help="time units to wait for the core MBIST run")
    ap.add_argument("--cpu-wait", type=int, default=0)
    ap.add_argument("--no-tap", action="store_true", help="leave the register test out")
    args = ap.parse_args()
    s = build(args.tck_half, args.core_wait, args.cpu_wait, tap=not args.no_tap)
    args.out.write_text("\n".join(s.lines) + "\n")
    args.out.with_suffix(".reads.json").write_text(json.dumps(s.reads))
    print(f"steps {len(s.lines)} units {s.t} scans {len(s.reads)}")


if __name__ == "__main__":
    main()
