"""The pin-scan view of the Sky130 SoC SDC (tools/dft/make_scan_analysis_sdc.py --scan-mode)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONSTRAINTS = ROOT / "pnr" / "sky130" / "soc" / "constraints"

_spec = importlib.util.spec_from_file_location(
    "make_scan_analysis_sdc", ROOT / "tools/dft/make_scan_analysis_sdc.py"
)
assert _spec is not None and _spec.loader is not None
mk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mk)

REPO_SDC = (CONSTRAINTS / "sky130_soc.sdc").read_text(encoding="utf-8")
SCAN = mk.make_scan_mode(REPO_SDC)
BLOCK = (CONSTRAINTS / "sky130_soc_scan_view.sdc").read_text(encoding="utf-8")


def _code(text):
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def test_scan_en_is_not_false_pathed_and_has_a_named_input_delay():
    code = _code(SCAN)
    assert "foreach _dft_p {scan_mode_i scan_rst_ni scan_in_i} {" in code
    assert "set scan_en_delay_ns 0.0" in code
    assert "set_input_delay $scan_en_delay_ns -clock scan_clk $_se_port" in code
    assert "set_false_path -from $_se_port" not in code


def test_block_follows_the_scan_clock():
    assert SCAN.endswith(BLOCK)
    assert SCAN.index("create_clock -name scan_clk") < SCAN.index("set scan_en_delay_ns")


def test_functional_sdc_holds_none_of_the_scan_view_text():
    assert "scan_en_delay_ns" not in REPO_SDC
    assert "scan_s1_q" not in REPO_SDC


def test_each_exception_has_a_guard_that_stops_the_run():
    code = _code(BLOCK)
    assert code.count('error "SCAN-VIEW:') == 6
    for net in ("u_crypto.scan_s1_q", "u_crypto.scan_s2_q", "u_crypto.scan_prev_q"):
        assert net in code
