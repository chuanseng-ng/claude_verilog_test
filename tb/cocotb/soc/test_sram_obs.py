"""
test_sram_obs.py -- cocotb verification of rtl/soc/dft/sram_obs.sv (SRAM boundary observe flops) via
the standalone wrapper tb_sram_obs.sv and the golden pair code in tb/models/sram_obs_model.py.

Instances: u_a (N=59, K=12), u_b (N=48, K=12), u_c (N=3, K=3).
Tests:
  test_single_bit_flip_every_input: from a random base vector, flipping any one input bit changes
      obs_q one clock later, in exactly the two flops of that bit's pair.
  test_every_two_bit_flip_changes_obs_q: flipping any two input bits changes obs_q (no aliasing of a
      double error), and the change equals the XOR of the two pair masks.
  test_random_vectors_match_model: random vectors over many clocks give obs_q == model, one clock late.
  test_pair_table_is_unique: the model's pair table has no duplicate and no unused flop.
A mutant of sram_obs.sv (two bits sharing a pair, or a dropped tap) must fail these tests; the
campaign is tools/verif/mutate_sram_obs.py.
Run: make -C tb/cocotb/soc sram_obs
Doc: tm:ch:dft-architecture
"""

import random
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge

_PROJ_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(_PROJ_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJ_ROOT))

from tb.models import sram_obs_model as model  # noqa: E402

CLK_PERIOD_NS = 10
# (input signal, output signal, N, K)
INSTANCES = (("a_i", "a_q_o", 59, 12), ("b_i", "b_q_o", 48, 12), ("c_i", "c_q_o", 3, 3))


async def start(dut):
    cocotb.start_soon(Clock(dut.clk_i, CLK_PERIOD_NS, units="ns").start())
    dut.a_i.value = 0
    dut.b_i.value = 0
    dut.c_i.value = 0
    for _ in range(3):
        await FallingEdge(dut.clk_i)


async def step(dut, name_i, name_q, vec):
    """Drive vec at a falling edge, then read the flops at the next falling edge (one rising edge between)."""
    getattr(dut, name_i).value = vec
    await FallingEdge(dut.clk_i)
    return int(getattr(dut, name_q).value)


@cocotb.test()
async def test_single_bit_flip_every_input(dut):
    await start(dut)
    rng = random.Random(1)
    for name_i, name_q, n, k in INSTANCES:
        masks = model.tap_masks(n, k)
        table = model.pair_table(n, k)
        base = rng.getrandbits(n)
        q0 = await step(dut, name_i, name_q, base)
        assert q0 == model.obs_next(n, k, base), f"{name_i}: base vector"
        for i in range(n):
            q1 = await step(dut, name_i, name_q, base ^ (1 << i))
            changed = q0 ^ q1
            a, b = table[i]
            assert changed == (1 << a) | (1 << b), f"{name_i} bit {i}: flops changed {changed:#x}, pair ({a},{b})"
            assert changed == masks_hit(masks, i)
            q0 = await step(dut, name_i, name_q, base)
            assert q0 == model.obs_next(n, k, base)


def masks_hit(masks, i):
    return sum(1 << j for j, m in enumerate(masks) if (m >> i) & 1)


@cocotb.test()
async def test_every_two_bit_flip_changes_obs_q(dut):
    await start(dut)
    rng = random.Random(2)
    for name_i, name_q, n, k in INSTANCES:
        base = rng.getrandbits(n)
        q0 = await step(dut, name_i, name_q, base)
        for i in range(n):
            for j in range(i + 1, n):
                q1 = await step(dut, name_i, name_q, base ^ (1 << i) ^ (1 << j))
                want = masks_hit(model.tap_masks(n, k), i) ^ masks_hit(model.tap_masks(n, k), j)
                assert want != 0
                assert q0 ^ q1 == want, f"{name_i} bits {i},{j}: changed {q0 ^ q1:#x}, expected {want:#x}"
                q0 = await step(dut, name_i, name_q, base)


@cocotb.test()
async def test_random_vectors_match_model(dut):
    await start(dut)
    rng = random.Random(3)
    for name_i, name_q, n, k in INSTANCES:
        for _ in range(400):
            v = rng.getrandbits(n)
            q = await step(dut, name_i, name_q, v)
            assert q == model.obs_next(n, k, v), f"{name_i}: vector {v:#x} gave {q:#x}"


@cocotb.test()
async def test_pair_table_is_unique(dut):
    for _, _, n, k in INSTANCES:
        t = model.pair_table(n, k)
        assert len(set(t)) == n
        used = {x for p in t for x in p}
        assert used == set(range(k)), f"K={k}: unused flops {set(range(k)) - used}"
