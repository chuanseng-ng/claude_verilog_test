"""Tests of tools/verif/cpu_reset_pc.py, which gives the netlist proofs their reset PC.

The proof must not take the value from the netlist that it judges, so every case where the netlist
and the config disagree must fail, except the one committed netlist that is pinned by sha256.
"""

from __future__ import annotations

import gzip
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "verif"))

import cpu_reset_pc as tool  # type: ignore[import-not-found]  # noqa: E402

from tb.tests.test_check_macro_params import (  # noqa: E402
    BOOT,
    NETLIST_REL,
    make_tree,
    tiny_netlist,
)


def listed_tree(tmp_path: Path) -> Path:
    """A tree with a listed committed netlist that resets to 0; the config says BOOT."""
    root = make_tree(tmp_path, netlist_pc=0)
    digest = hashlib.sha256((root / NETLIST_REL).read_bytes()).hexdigest()
    (root / "tools/verif/macro_param_expected_mismatch.txt").write_text(
        f"{NETLIST_REL} RESET_PC 0x0 0x{BOOT:x} {digest}\n"
    )
    return root


def netlist_file(tmp_path: Path, pc: int, extra: str = "") -> Path:
    """A plain netlist file, as the proof takes it."""
    path = tmp_path / "given.nl.v"
    path.write_text(tiny_netlist(pc) + extra)
    return path


def run(
    root: Path, netlist: Path | None, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str, str]:
    """(exit code, stdout, stderr)."""
    args = ["--root", str(root)]
    if netlist:
        args += ["--netlist", str(netlist)]
    code = tool.main(args)
    out = capsys.readouterr()
    return code, out.out.strip(), out.err


def test_value_comes_from_the_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Without a netlist, the value is the config value."""
    code, value, note = run(make_tree(tmp_path), None, capsys)
    assert (code, value) == (0, "00001000")
    assert "no netlist was checked" in note


def test_matching_netlist_passes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A netlist that agrees with the config passes."""
    root = make_tree(tmp_path)
    code, value, note = run(root, netlist_file(tmp_path, BOOT), capsys)
    assert (code, value) == (0, "00001000")
    assert "agrees" in note and "EXPECTED MISMATCH" not in note


@pytest.mark.parametrize("pc", [0, 0x2000, 0x1004])
def test_wrong_reset_address_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], pc: int
) -> None:
    """A netlist with another reset address fails and prints no value."""
    root = make_tree(tmp_path)
    code, value, note = run(root, netlist_file(tmp_path, pc), capsys)
    assert (code, value) == (1, "")
    assert "RESET PC FAIL" in note


@pytest.mark.parametrize("compressed", [True, False])
def test_listed_old_netlist_passes_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], compressed: bool
) -> None:
    """The pinned netlist passes, compressed or not."""
    root = listed_tree(tmp_path)
    given = root / NETLIST_REL
    if not compressed:
        given = tmp_path / "copy.nl.v"
        given.write_bytes(gzip.decompress((root / NETLIST_REL).read_bytes()))
    code, value, note = run(root, given, capsys)
    assert (code, value) == (0, "00000000")
    assert "EXPECTED MISMATCH" in note


def test_list_line_does_not_cover_another_netlist(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A changed copy of the pinned netlist fails."""
    root = listed_tree(tmp_path)
    code, value, _ = run(root, netlist_file(tmp_path, 0, "// one more line\n"), capsys)
    assert (code, value) == (1, "")


def test_list_line_with_an_old_digest_covers_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A list line is void after the file changes."""
    root = listed_tree(tmp_path)
    text = tiny_netlist(0) + "// new views\n"
    (root / NETLIST_REL).write_bytes(gzip.compress(text.encode()))
    given = tmp_path / "given.nl.v"
    given.write_text(text)
    assert run(root, given, capsys)[0] == 1


def test_config_without_the_override_rejects_a_boot_netlist(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The RTL default applies if unset."""
    root = make_tree(tmp_path, config_param=None)
    assert run(root, None, capsys)[1] == "00000000"
    assert run(root, netlist_file(tmp_path, BOOT), capsys)[0] == 1


def test_unreadable_reset_value_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An unknown PC bit is an error, never a pass."""
    root = make_tree(tmp_path)
    given = tmp_path / "x.nl.v"
    given.write_text(tiny_netlist(BOOT, unreset_bit=5))
    code, value, note = run(root, given, capsys)
    assert (code, value) == (2, "")
    assert "RESET PC ERROR" in note


def test_repository_config_and_committed_netlist(capsys: pytest.CaptureFixture[str]) -> None:
    """Holds before and after the next CPU harden."""
    assert run(ROOT, None, capsys)[1] == "00001000"
    code, value, note = run(ROOT, ROOT / NETLIST_REL, capsys)
    listed = NETLIST_REL in (ROOT / "tools/verif/macro_param_expected_mismatch.txt").read_text()
    assert code == 0
    assert value == ("00000000" if listed else "00001000")
    assert ("EXPECTED MISMATCH" in note) is listed


def test_proof_script_stops_on_a_wrong_reset_address(tmp_path: Path) -> None:
    """The proof exits before it builds an arm."""
    work = tmp_path / "work"
    work.mkdir()
    (work / "compare.out").write_text("stale IDENTICAL\n")
    done = subprocess.run(
        [
            "bash",
            str(ROOT / "tools/verif/gls/sky130/run_netlist_proof.sh"),
            str(netlist_file(tmp_path, 0x2000)),
            str(work),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert done.returncode == 1, done.stdout + done.stderr
    assert "RESET PC FAIL" in done.stdout
    assert "no differential was run" in done.stdout
    assert not (work / "rtl_arm").exists()
    assert not (work / "compare.out").exists()
