"""tools/fw/gen_boot_rom_sv.py: the boot ROM constants are the approved image, or the build stops.

Doc: ds:ch:mod-boot
"""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "fw"))

import gen_boot_rom_sv as gen  # type: ignore[import-not-found]  # noqa: E402

IMAGE = gen.HEX.read_text().splitlines()


def _make_value(name: str) -> str:
    """Return the value of variable `name` in pnr/Makefile, with continuation lines joined."""
    text = (ROOT / "pnr" / "Makefile").read_text().replace("\\\n", " ")
    hit = re.search(rf"^{name}\s*:?=(.*)$", text, re.MULTILINE)
    assert hit, f"{name} is not in pnr/Makefile"
    return hit.group(1)


def test_committed_module_matches_the_approved_image() -> None:
    """The committed module equals a fresh one."""
    assert gen.main(["--check"]) == 0


def test_every_word_is_in_the_module() -> None:
    """Read the constants back from the text: column, row and value of each term."""
    text = gen.OUT.read_text()
    words = [0] * gen.ROM_WORDS
    for block in re.finditer(r"assign row_data_(\d+) = .*?\);\n", text, re.DOTALL):
        for col, value in re.findall(r"col\[(\d+)\]\}\} & 32'h([0-9a-f]{8})", block.group(0)):
            words[gen.COLS * int(block.group(1)) + int(col)] = int(value, 16)
    assert words == [int(line, 16) for line in IMAGE]


@pytest.mark.parametrize(
    ("lines", "reason"),
    [
        (IMAGE[:-1], "is short: 1023 lines"),
        (IMAGE + ["00000000"], "is long: 1025 lines"),
        ([], "is short: 0 lines"),
        (["zzzzzzzz"] + IMAGE[1:], "line 1 is not 8 lowercase hex digits"),
        ([f"{int(IMAGE[0], 16) ^ 1:08x}"] + IMAGE[1:], "is not the approved image"),
    ],
    ids=["short", "long", "empty", "bad-line", "one-bit-changed"],
)
def test_bad_image_stops_the_generator(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], lines: list[str], reason: str
) -> None:
    """A short, long or changed image gives an error and no module."""
    image = tmp_path / "boot_rom.hex"
    image.write_text("".join(f"{line}\n" for line in lines))
    out = tmp_path / "boot_rom_image.sv"
    assert gen.main(["--hex", str(image), "--out", str(out)]) == 1
    assert reason in capsys.readouterr().err
    assert not out.exists()


def test_missing_image_stops_the_generator(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A missing image gives an error and no module."""
    out = tmp_path / "boot_rom_image.sv"
    assert gen.main(["--hex", str(tmp_path / "none.hex"), "--out", str(out)]) == 2
    assert "is missing" in capsys.readouterr().err
    assert not out.exists()


def test_stale_module_fails_the_check(tmp_path: Path) -> None:
    """An edited module fails --check."""
    out = tmp_path / "boot_rom_image.sv"
    out.write_text(gen.OUT.read_text().replace("32'h", "32'h0", 1))
    assert gen.main(["--check", "--out", str(out)]) == 1


def test_only_the_sky130_soc_build_sets_the_define() -> None:
    """The image is approved for the Sky130 SoC only."""
    assert "--define=BOOT_ROM_IMAGE" in _make_value("SKY130_SOC_SV2V_DEFINES")
    text = (ROOT / "pnr" / "Makefile").read_text().replace("\\\n", " ")
    lines = [ln for ln in text.splitlines() if "--define=BOOT_ROM_IMAGE" in ln]
    assert len(lines) == 1, f"BOOT_ROM_IMAGE is set in more than one place: {lines}"
