"""sram_obs_model.py -- golden model of the observe-flop pair code in rtl/soc/dft/sram_obs.sv.

Contract: N input bits feed K flops. Bit i goes to exactly two flops (a_i, b_i). The pairs are the
two-element subsets of {0..K-1} with a < b, in lexicographic order, and bit i takes pair number i.
Flop j holds the XOR of the input bits that tap it, sampled on each rising clock edge.
Because every pair is unique, a single-bit error toggles two flops, and any two-bit error toggles
at least one flop. The RTL implements what this file computes.
Run: python3 tb/models/sram_obs_model.py (self-check of the pair table).
Doc: tm:ch:dft-architecture
"""

from __future__ import annotations

from itertools import combinations
from math import comb


def pair_table(n: int, k: int) -> list[tuple[int, int]]:
    """Pair (a, b) for every input bit 0..n-1."""
    if k < 2 or comb(k, 2) < n:
        raise ValueError(f"C({k},2) = {comb(k, 2) if k >= 2 else 0} cannot give {n} unique pairs")
    return list(combinations(range(k), 2))[:n]


def tap_masks(n: int, k: int) -> list[int]:
    """Mask of the input bits that flop j taps, for j in 0..k-1."""
    masks = [0] * k
    for i, (a, b) in enumerate(pair_table(n, k)):
        masks[a] |= 1 << i
        masks[b] |= 1 << i
    return masks


def obs_next(n: int, k: int, obs: int) -> int:
    """Value of the K flops after one clock edge that samples `obs`."""
    q = 0
    for j, m in enumerate(tap_masks(n, k)):
        q |= (bin(obs & m).count("1") & 1) << j
    return q


def selfcheck() -> None:
    for n, k in ((59, 12), (48, 12), (66, 12), (3, 3)):
        t = pair_table(n, k)
        assert len(set(t)) == n, "duplicate pair"
        assert all(a < b for a, b in t)
        for i in range(n):
            assert obs_next(n, k, 1 << i) != 0
            for j in range(i + 1, n):
                assert obs_next(n, k, (1 << i) | (1 << j)) != 0, (n, i, j)
    for n, k in ((67, 12), (4, 3), (5, 1)):
        try:
            pair_table(n, k)
        except ValueError:
            continue
        raise AssertionError(f"pair_table({n},{k}) must be rejected")


if __name__ == "__main__":
    selfcheck()
    print("sram_obs_model selfcheck OK")
