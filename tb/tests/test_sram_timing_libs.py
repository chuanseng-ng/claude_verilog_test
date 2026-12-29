"""pnr/scripts/gen_sram_timing_libs.py: SRAM Liberty views per corner family.

Doc: tm:pd:sky130-sram-timing-views
"""

import importlib.util
import os
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "gen_sram_timing_libs", REPO / "pnr/scripts/gen_sram_timing_libs.py"
)
assert _SPEC is not None and _SPEC.loader is not None
gen = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gen)


def _values(text, bus, table):
    block = text.partition(f"bus({bus})")[2]
    m = re.search(table + r"\(CELL_TABLE\)\s*\{.*?values\(\"([^\"]+)\"", block, re.S)
    return [float(x) for x in m.group(1).split(",")]


@pytest.mark.parametrize("corner", list(gen.CORNERS))
@pytest.mark.parametrize("port", [0, 1])
def test_committed_view_holds_the_table_values(corner, port):
    text = gen.view_path(corner).read_text()
    data = gen.read_table(gen.TABLE, gen.MACRO, corner)[port]
    assert _values(text, f"dout{port}", "cell_rise") == [d[1] for d in data]
    assert _values(text, f"dout{port}", "fall_transition") == [d[2] for d in data]


@pytest.mark.parametrize("corner", list(gen.CORNERS))
def test_committed_view_hold_and_transition_limits(corner):
    text = gen.view_path(corner).read_text()
    expected = -0.056 + gen.CORNERS[corner][2]
    holds = re.findall(r"hold_rising;.*?values\(\"(-?[\d.]+)", text, re.S)
    assert holds and all(abs(float(h) - expected) < 1e-3 for h in holds)
    assert not re.search(r"max_transition\s*:\s*0\.04\b", text)
    assert f"library (sky130_sram_1kbyte_1rw1r_32x256_8_{corner}_lib)" in text


def test_slow_read_is_slower_than_typical_and_fast_is_fastest():
    delay = {c: gen.read_table(gen.TABLE, gen.MACRO, c)[0][1][1] for c in gen.CORNERS}
    assert delay["ff"] < delay["tt"] < delay["ss"]


def test_incomplete_table_is_refused(tmp_path):
    table = tmp_path / "t.csv"
    table.write_text(
        f"macro,corner,port,load_pf,delay_ns,slew_ns,source\n{gen.MACRO},tt,0,0.05,5,0.7,x\n"
    )
    with pytest.raises(ValueError, match="need three loads"):
        gen.read_table(table, gen.MACRO, "tt")


def test_unexpected_pdk_liberty_is_refused():
    with pytest.raises(ValueError, match="library name"):
        gen.make_view("library (something_else){ }", gen.TABLE, "tt")


def test_committed_views_match_the_pdk_source():
    root = os.environ.get("PDK_ROOT") or str(
        Path.home() / ".ciel/ciel/sky130/versions/0fe599b2afb6708d281543108caf8310912f54af"
    )
    if not (Path(root) / gen.PDK_LIB).is_file():
        pytest.skip("sky130 PDK not installed")
    assert gen.main(["--check", "--pdk-lib", str(Path(root) / gen.PDK_LIB)]) == 0
