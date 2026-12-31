"""pnr/scripts/gen_sram_timing_libs.py: SRAM Liberty views per corner family.

Doc: tm:pd:sky130-sram-timing-views
"""

import importlib.util
import json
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


@pytest.mark.parametrize("macro", [gen.MACRO, gen.MACRO_4K])
@pytest.mark.parametrize("corner", list(gen.CORNERS))
def test_dout_load_limit_is_the_largest_simulated_load(macro, corner):
    text = gen.view_path(corner, macro).read_text()
    data = gen.read_table(gen.TABLE, macro, corner)
    for port in (0, 1):
        block = text.partition(f"bus(dout{port})")[2].partition("bus(")[0]
        assert re.findall(r"max_capacitance\s*:\s*([\d.]+)", block) == [f"{data[port][-1][0]:g}"]
    assert len(re.findall(r"max_capacitance", text)) == 2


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


# Delays of the table loads from the SPICE runs of the extracted 4 KB macro: the largest read
# of a port at tt and ss, the smallest at ff.
SIM_4K = {
    ("tt", 0): (5.51, 5.68, 8.87),
    ("tt", 1): (5.86, 6.04, 9.21),
    ("ss", 0): (10.98, 11.30, 16.83),
    ("ss", 1): (11.89, 12.25, 17.76),
    ("ff", 0): (3.29, 3.39, 5.58),
    ("ff", 1): (3.41, 3.51, 5.71),
}
SIM_1K_PORT1 = {"tt": (4.77, 5.25, 8.41), "ss": (8.07, 10.29, 15.80), "ff": (2.77, 3.12, 5.30)}
# Port 0 of the 1 KB macro: the CPU macro was built with these values. They must not move.
KEPT_1K_PORT0 = {
    "tt": [(4.84, 0.2), (5.00, 0.7), (8.10, 6.8)],
    "ss": [(9.60, 0.5), (9.75, 1.5), (15.20, 9.0)],
    "ff": [(2.90, 0.2), (3.00, 0.7), (4.86, 6.8)],
}


def _delays(macro, corner, port):
    return [d[1] for d in gen.read_table(gen.TABLE, macro, corner)[port]]


@pytest.mark.parametrize("corner", ["tt", "ss"])
@pytest.mark.parametrize("port", [0, 1])
def test_four_kbyte_setup_values_carry_ten_percent_over_the_simulation(corner, port):
    for sim, used in zip(SIM_4K[corner, port], _delays(gen.MACRO_4K, corner, port), strict=True):
        assert sim * 1.10 - 1e-9 <= used <= sim * 1.10 + 0.05


@pytest.mark.parametrize("port", [0, 1])
def test_four_kbyte_fast_values_are_not_later_than_the_simulation(port):
    used = _delays(gen.MACRO_4K, "ff", port)
    assert all(u <= s for u, s in zip(used, SIM_4K["ff", port], strict=True))


@pytest.mark.parametrize("corner", list(gen.CORNERS))
def test_one_kbyte_port1_is_the_simulation_and_port0_is_unchanged(corner):
    assert _delays(gen.MACRO, corner, 1) == list(SIM_1K_PORT1[corner])
    port0 = gen.read_table(gen.TABLE, gen.MACRO, corner)[0]
    assert [(d[1], d[2]) for d in port0] == KEPT_1K_PORT0[corner]


@pytest.mark.parametrize("corner", list(gen.CORNERS))
@pytest.mark.parametrize("port", [0, 1])
def test_four_kbyte_committed_view_holds_the_table_values(corner, port):
    text = gen.view_path(corner, gen.MACRO_4K).read_text()
    data = gen.read_table(gen.TABLE, gen.MACRO_4K, corner)[port]
    assert _values(text, f"dout{port}", "cell_rise") == [d[1] for d in data]
    assert f"library (sky130_sram_4kbyte_1rw1r_32x1024_8_{corner}_lib)" in text


@pytest.mark.parametrize("name", ["config.json", "config_rccal.json"])
def test_soc_configs_select_the_corner_views(name):
    cfg = json.loads((REPO / "pnr/sky130/soc" / name).read_text())
    libs = cfg["MACROS"]["sky130_sram_4kbyte_1rw1r_32x1024_8"]["lib"]
    assert sorted(libs) == ["*_ff_n40C_1v95", "*_ss_100C_1v60", "*_tt_025C_1v80"]
    for key, paths in libs.items():
        corner = key.split("_")[1]
        assert paths == [f"dir::../sram_timing/{gen.view_path(corner, gen.MACRO_4K).name}"]


@pytest.mark.parametrize(
    "script, views", [("sta_load_sky130_soc.tcl", 2), ("check_cdc_timing_sky130.tcl", 1)]
)
def test_soc_sta_scripts_select_the_corner_views(script, views):
    text = (REPO / "pnr/scripts" / script).read_text()
    assert "TT_1p8V_25C.lib" not in text
    assert text.count("sram_timing") == views
