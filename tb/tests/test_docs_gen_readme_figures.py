"""Tests for tools/docs/gen_readme_figures.py."""

import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "docs"))

import gen_readme_figures as gen  # type: ignore[import-not-found]  # noqa: E402  # pylint: disable=import-error


def make_root(tmp_path: Path) -> Path:
    """Return a tree that holds only the RTL package that the generator reads."""
    target = tmp_path / gen.PERIPH_PKG
    target.parent.mkdir(parents=True)
    shutil.copy(ROOT / gen.PERIPH_PKG, target)
    return tmp_path


def test_committed_figures_are_in_sync() -> None:
    """The committed SVG files match the generator."""
    assert gen.main(["--check"]) == 0


def test_figures_are_well_formed_xml() -> None:
    """Each figure parses as XML."""
    for text in gen.figures(ROOT).values():
        ET.fromstring(text)


def test_check_detects_a_changed_file(tmp_path: Path) -> None:
    """The check fails on a missing or changed file."""
    root = make_root(tmp_path)
    args = ["--root", str(root)]
    assert gen.main([*args, "--check"]) == 1
    assert gen.main(args) == 0
    assert gen.main([*args, "--check"]) == 0
    first = next(iter(gen.figures(root)))
    (root / first).write_text("<svg/>", encoding="utf-8")
    assert gen.main([*args, "--check"]) == 1


def test_missing_apb_slot_is_an_error(tmp_path: Path) -> None:
    """A package without one slot index is refused."""
    root = make_root(tmp_path)
    package = root / gen.PERIPH_PKG
    text = re.sub(
        r"localparam int unsigned APB_NPU\s*=\s*13;", "", package.read_text(encoding="utf-8")
    )
    package.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="complete list"):
        gen.apb_slots(root)
