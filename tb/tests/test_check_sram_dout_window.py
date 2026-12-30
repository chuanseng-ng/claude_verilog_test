"""tools/verif/check_sram_dout_window.py: the dout validity window after the next rising edge.

Doc: tm:pd:sky130-sram-timing-views
"""

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "check_sram_dout_window", REPO / "tools/verif/check_sram_dout_window.py"
)
assert _SPEC is not None and _SPEC.loader is not None
chk = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(chk)

CELL = "sky130_sram_4kbyte_1rw1r_32x1024_8"
NS = 1e-9


def path(capture_ns, data_ns, *, clock="core_clk", edge="rise", endpoint="f/D"):
    """The SRAM clock insertion is fixed; capture_ns is the capture clock arrival plus hold."""
    return {
        "endpoint": endpoint,
        "startpoint": "u/dout0[0]",
        "source_clock": "core_clk",
        "target_clock": clock,
        "target_clock_edge": edge,
        "source_clock_path": [{"arrival": 12.5 * NS}, {"arrival": 13.5 * NS}],
        "source_path": [
            {"cell": CELL, "pin": "u/dout0[0]", "arrival": 17.0 * NS},
            {"arrival": (17.0 + data_ns) * NS},
        ],
        "target_clock_path": [{"arrival": 0.0}, {"arrival": capture_ns * NS}],
        "data_arrival_time": (17.0 + data_ns) * NS,
        "required_time": capture_ns * NS,
    }


def run(tmp_path, paths, *extra):
    report = tmp_path / "r.json"
    report.write_text(json.dumps({"checks": paths}))
    return chk.main([str(report), "--corner", "ff", *extra])


def test_late_capture_clock_inside_the_window_passes(tmp_path, capsys):
    # margin = 1.0 + 2.14 + 0.2 - 3.0 = 0.34
    assert run(tmp_path, [path(3.0, 0.2)]) == 0
    assert "worst margin 0.340" in capsys.readouterr().out


def test_capture_clock_after_the_window_fails(tmp_path, capsys):
    # negative control: 1.0 + 2.14 + 0.2 - 3.5 = -0.16
    assert run(tmp_path, [path(3.0, 0.2), path(3.5, 0.2, endpoint="late/D")]) == 1
    assert "late/D" in capsys.readouterr().out


def test_window_override_turns_a_pass_into_a_failure(tmp_path):
    assert run(tmp_path, [path(3.0, 0.2)], "--window-ns", "1.0") == 1


def test_capture_on_a_falling_edge_fails(tmp_path):
    assert run(tmp_path, [path(3.0, 0.2, edge="fall")]) == 1


def test_other_clock_is_counted_and_not_checked(tmp_path, capsys):
    assert run(tmp_path, [path(3.0, 0.2), path(9.0, 0.2, clock="tck")]) == 0
    assert "1 paths to another clock" in capsys.readouterr().out


@pytest.mark.parametrize("paths", [[], [path(9.0, 0.2, clock="tck")]])
def test_nothing_checked_is_an_error(tmp_path, paths):
    assert run(tmp_path, paths) == 2


def test_unknown_macro_is_an_error(tmp_path):
    bad = path(3.0, 0.2)
    bad["source_path"][0]["cell"] = "sky130_sram_2kbyte_1rw1r_32x512_8"
    assert run(tmp_path, [bad]) == 2
