"""Checks of the ASIC boot ROM image (sw/bootrom) that need no toolchain and no simulator.

The image and its manifest are current, the vector table of selftest.S holds correct answers, and a
model of the AES core shows that the vectors detect each stuck-at fault on the outputs of the 256
key and round-key flops. The model does not cover faults inside the logic around those flops.

Doc: ds:mod:crypto-accel
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "fw"))
sys.path.insert(0, str(ROOT))

import boot_rom_image as img  # type: ignore[import-not-found]  # noqa: E402

from tb.models import aes128_model as aes  # noqa: E402


def table() -> list[tuple[bytes, bytes, bytes]]:
    """Return the (key, block, expected) rows of the vector table in selftest.S."""
    text = (ROOT / "sw/bootrom/selftest.S").read_text()
    body = text[text.index("selftest_vectors:") : text.index("selftest_vectors_end:")]
    words = [bytes.fromhex(w) for w in re.findall(r"0x([0-9a-f]{8})", body)]
    blocks = [b"".join(words[i : i + 4]) for i in range(0, len(words), 4)]
    return [(blocks[i], blocks[i + 1], blocks[i + 2]) for i in range(0, len(blocks), 3)]


def _force(value: bytes, bit: int, level: int) -> bytes:
    v = int.from_bytes(value, "big")
    v = v | (1 << bit) if level else v & ~(1 << bit)
    return v.to_bytes(16, "big")


def faulty_encrypt(key: bytes, block: bytes, flop: str, bit: int, level: int) -> bytes:
    """Encrypt as aes128_core does, with one bit of key_q or rk_q stuck at `level`."""
    if flop == "key_q":
        key = _force(key, bit, level)
    rk = key  # the idle core loads rk_q from the key; the whitening reads the key itself
    state = bytes(a ^ b for a, b in zip(block, key))
    rcon = 1
    for rnd in range(1, aes.NUM_ROUNDS + 1):
        if flop == "rk_q":
            rk = _force(rk, bit, level)
        rk = aes.next_round_key(rk, rcon)
        state = aes.shift_rows(aes.sub_bytes(state))
        if rnd != aes.NUM_ROUNDS:
            state = aes.mix_columns(state)
        state = bytes(a ^ b for a, b in zip(state, rk))
        rcon = aes.xtime(rcon)
    return state


def test_committed_image_matches_its_sources() -> None:
    assert img.check() == []


def test_check_reports_a_changed_image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lines = img.HEX.read_text().splitlines()
    lines[0] = f"{int(lines[0], 16) ^ 1:08x}"
    bad = tmp_path / img.HEX.name
    bad.write_text("\n".join(lines) + "\n")
    monkeypatch.setattr(img, "HEX", bad)
    assert any("manifest hash" in fault for fault in img.check())


def test_image_is_padded_to_the_rom_size() -> None:
    text = img.image_hex(b"\x13\x00\x00\x00\xaa")
    assert text.splitlines()[:3] == ["00000013", "000000aa", "00000000"]
    assert len(text.splitlines()) == img.ROM_WORDS
    with pytest.raises(ValueError):
        img.image_hex(bytes(4 * img.ROM_WORDS + 1))


def test_table_holds_correct_answers() -> None:
    rows = table()
    assert len(rows) == 3
    for key, block, expected in rows:
        assert aes.encrypt_block(key, block) == expected
    (k1, p1, c1), (k2, p2, _), (k3, p3, _) = rows
    assert c1.hex() == "3925841d02dc09fbdc118597196a0b32"  # FIPS-197 Appendix B
    assert bytes(a ^ b for a, b in zip(k1, k2)) == b"\xff" * 16
    assert bytes(a ^ b for a, b in zip(p1, p2)) == b"\xff" * 16
    assert k3 == p3 == bytes(16)


def test_table_is_in_the_image() -> None:
    words = img.HEX.read_text().split()
    flat = [b[i : i + 4].hex() for row in table() for b in row for i in range(0, 16, 4)]
    assert any(words[i : i + len(flat)] == flat for i in range(len(words)))


def test_fault_model_without_a_fault_is_aes() -> None:
    for key, block, expected in table():
        assert faulty_encrypt(key, block, "none", 0, 0) == expected


@pytest.mark.parametrize("flop", ["key_q", "rk_q"])
def test_each_stuck_flop_bit_changes_a_shown_ciphertext(flop: str) -> None:
    rows = table()
    unseen = [
        (bit, level)
        for bit in range(128)
        for level in (0, 1)
        if all(faulty_encrypt(k, p, flop, bit, level) == c for k, p, c in rows)
    ]
    assert unseen == []


def test_one_vector_alone_leaves_stuck_faults_unseen() -> None:
    """Negative control of the fault check: without the complement, a stuck key bit can hide."""
    key, block, expected = table()[0]
    own_value = int.from_bytes(key, "big") & 1
    assert faulty_encrypt(key, block, "key_q", 0, own_value) == expected
