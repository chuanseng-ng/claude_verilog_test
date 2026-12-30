"""CVT.WriteLEF: the Magic LEF writer must read each macro from its LEF view, never from its GDS.

write_lef.tcl runs under tclsh with stand-ins for the two LibreLane scripts that it sources.
Doc: tm:pd:sky130-sram-timing-views
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "pnr/sky130/soc/plugin"
TCL = PLUGIN / "librelane_plugin_cvt_sky130/tcl/write_lef.tcl"
TCLSH = shutil.which("tclsh")

READ_TCL = """
proc read_macro_gds {} { puts GDS_READ }
proc read_macro_lef {} { puts LEF_READ }
"""


def _run(tmp_path: Path, lef_tcl: str) -> subprocess.CompletedProcess[str]:
    assert TCLSH is not None
    common = tmp_path / "magic/common"
    common.mkdir(parents=True)
    (common / "read.tcl").write_text(READ_TCL)
    (tmp_path / "magic/lef.tcl").write_text(lef_tcl)
    script = (
        f"set ::env(SCRIPTS_DIR) {{{tmp_path}}}\nset ::env(MAGIC_LEF_WRITE_USE_GDS) 0\n"
        f"source {{{TCL}}}\n"
    )
    return subprocess.run([TCLSH], input=script, capture_output=True, text=True, check=False)


@pytest.mark.skipif(TCLSH is None, reason="needs tclsh")
def test_macro_is_read_from_its_lef_after_lef_tcl_reads_the_procs_again(tmp_path):
    run = _run(tmp_path, "source $::env(SCRIPTS_DIR)/magic/common/read.tcl\nread_macro_gds\n")
    assert run.returncode == 0, run.stderr
    assert run.stdout.split() == ["LEF_READ"]


@pytest.mark.skipif(TCLSH is None, reason="needs tclsh")
def test_fails_when_lef_tcl_no_longer_reads_macros_that_way(tmp_path):
    run = _run(tmp_path, "puts written\n")
    assert run.returncode == 1
    assert "no macro LEF was read" in run.stderr


def test_cpu_config_substitutes_the_step_and_keeps_error_capture():
    cpu = json.loads((REPO / "pnr/sky130/cpu/config.json").read_text())
    assert cpu["meta"]["substituting_steps"] == {"Magic.WriteLEF": "CVT.WriteLEF"}
    assert cpu.get("MAGIC_CAPTURE_ERRORS", True) is True
    src = (PLUGIN / "cvt_scan_step.py").read_text()
    assert 'id = "CVT.WriteLEF"' in src and '"write_lef.tcl"' in src
