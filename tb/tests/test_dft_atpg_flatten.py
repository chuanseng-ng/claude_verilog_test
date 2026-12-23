"""flatten_netlist.py: one flat module from a top netlist and one macro netlist.

The names of the two modules cannot collide.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "dft" / "atpg"))

import flatten_netlist as fn  # type: ignore[import-not-found]  # noqa: E402
from netlist_lib import iter_cells  # type: ignore[import-not-found]  # noqa: E402

TOP = """module top (a, scan_in_i, y);
 input a;
 input [1:0] scan_in_i;
 output y;
 wire net1;
 wire \\bus[0] ;
 wire \\bus[1] ;
 sky130_fd_sc_hd__buf_1 _1_ (.A(a),
    .X(net1));
 macro u_m (.d_i(net1),
    .si({scan_in_i[1], scan_in_i[0]}),
    .q_o({\\bus[1] , \\bus[0] }));
 sky130_fd_sc_hd__buf_1 _2_ (.A(\\bus[0] ),
    .X(y));
endmodule
"""
MACRO = """module macro (d_i, si, q_o);
 input d_i;
 input [1:0] si;
 output [1:0] q_o;
 wire net1;
 wire \\u_x.r[0] ;
 sky130_fd_sc_hd__buf_1 _1_ (.A(d_i),
    .X(net1));
 sky130_fd_sc_hd__sdfxtp_1 _2_ (.D(net1), .SCD(si[1]),
    .Q(\\u_x.r[0] ));
 sky130_fd_sc_hd__buf_1 _3_ (.A(\\u_x.r[0] ), .X(q_o[0]));
 sky130_fd_sc_hd__conb_1 _4_ (.LO(net9));
 assign q_o[1] = net9;
endmodule
"""


def cells():
    """Flatten the example and return its cells by instance name."""
    return {c.inst: c for c in iter_cells(fn.flatten(TOP, MACRO))}


def test_colliding_names_stay_apart():
    """A cell name that both modules use gives two separate cells."""
    c = cells()
    assert set(c) == {"_1_", "_2_", "u_m._1_", "u_m._2_", "u_m._3_", "u_m._4_"}
    assert c["_1_"].pins == {"A": "a", "X": "net1"}
    assert c["u_m._1_"].pins == {"A": "net1", "X": "u_m.net1"}


def test_port_bits_take_the_parent_net():
    """Each macro port bit connects to the net of the parent."""
    c = cells()
    assert c["u_m._2_"].pins["SCD"] == "scan_in_i[1]"
    assert c["u_m._2_"].pins["Q"] == "u_m.u_x.r[0]"
    assert c["u_m._3_"].pins == {"A": "u_m.u_x.r[0]", "X": "bus[0]"}


def test_one_module_and_the_output_assign_is_kept():
    """The result is one module, and it keeps the output assigns."""
    text = fn.flatten(TOP, MACRO)
    assert text.count("endmodule") == 1 and "macro u_m" not in text
    assert "assign \\bus[1]  = \\u_m.net9 ;" in text
    assert "wire \\u_m.net1 ;" in text


def test_a_missing_instance_or_a_width_error_stops():
    """A missing macro instance or a wrong port width is an error."""
    with pytest.raises(SystemExit):
        fn.flatten(TOP.replace("macro u_m", "other u_m"), MACRO)
    with pytest.raises(SystemExit):
        fn.flatten(TOP.replace("{scan_in_i[1], scan_in_i[0]}", "{scan_in_i[1]}"), MACRO)
