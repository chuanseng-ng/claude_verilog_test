# ruff: noqa: E501
"""Tests for tools/dft/atpg/netlist_prep.py and the cut wrapper helpers in mk_cut.py.

Doc: cr:suite:test-dft-atpg-prep
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ATPG_DIR = Path(__file__).resolve().parents[2] / "tools" / "dft" / "atpg"
sys.path.insert(0, str(ATPG_DIR))

import audit_graph  # type: ignore[import-not-found]  # noqa: E402
import mk_cut  # type: ignore[import-not-found]  # noqa: E402
import netlist_prep as npp  # type: ignore[import-not-found]  # noqa: E402
import pattern_map  # type: ignore[import-not-found]  # noqa: E402

NETLIST = r"""module soc_top (tck_i, scan_clk_i, clk_i, d_i, q_o);
 input tck_i;
 input scan_clk_i;
 input clk_i;
 input d_i;
 output q_o;
 sky130_fd_sc_hd__clkbuf_4 _b0_ (.A(tck_i), .X(tck_buf));
 sky130_fd_sc_hd__clkinv_2 _i0_ (.A(tck_buf), .Y(tck_n));
 sky130_fd_sc_hd__dfrtp_1 _tapA_ (.CLK(tck_buf), .D(d_i), .RESET_B(rstn), .Q(tapA_q));
 sky130_fd_sc_hd__dfxtp_1 _tapB_ (.CLK(tck_n), .D(d_i), .Q(tapB_q));
 sky130_fd_sc_hd__dfstp_1 _tapC_ (.CLK(tck_buf), .D(d_i), .SET_B(rstn), .Q(tapC_q));
 sky130_fd_sc_hd__dfxtp_1 _sck_ (.CLK(scan_clk_i), .D(d_i), .Q(sck_q));
 sky130_fd_sc_hd__dfxtp_1 _key_ (.CLK(clk_buf), .D(d_i), .Q(\u_crypto.key_q[3] ));
 sky130_fd_sc_hd__dfxtp_1 _odd_ (.CLK(clk_i), .D(d_i), .Q(odd_q));
 sky130_fd_sc_hd__sdfrtp_1 _s1_ (.CLK(clk_i), .D(d_i), .RESET_B(rstn), .SCD(a), .SCE(b),
    .Q(\u_cpu_axi_cdc.u_aw_fifo.u_wr_ptr_to_rd.sync_q[0][0] ));
 sky130_fd_sc_hd__sdfxtp_1 _s2_ (.CLK(clk_i), .D(d_i), .SCD(a), .SCE(b), .Q(plain_q));
 sky130_fd_sc_hd__fill_4 FILLER_1 ();
 sky130_fd_sc_hd__tapvpwrvgnd_1 TAP_1 ();
 sky130_fd_sc_hd__diode_2 ANTENNA_1 (.DIODE(d_i));
endmodule
"""
KEY = r"u_crypto\.(key_q|g_aes\.u_aes\.rk_q)\["


def run(tmp_path, netlist=NETLIST, **kw):
    src = tmp_path / "n.v"
    src.write_text(netlist)
    out = tmp_path / "p.v"
    man = npp.prep(
        src,
        out,
        kw.get("key_qrx", KEY),
        ["tck_i", "scan_clk_i"],
        kw.get("hold_mask", True),
        kw.get("keep_unscanned", False),
        kw.get("full_scan", False),
        kw.get("tie1_qrx"),
    )
    return man, out.read_text()


def test_classification_counts(tmp_path):
    man, _ = run(tmp_path)
    assert man["flops_scan_cells"] == 2 and man["flops_unscanned"] == 6
    assert man["tck_flops"] == 3 and man["scan_clk_flops"] == 1 and man["crypto_key_flops"] == 1
    assert man["other_unscanned_flops"] == 1 and man["other_unscanned_examples"] == ["_odd_"]
    assert man["hold_masked_flops"] == 1
    assert man["physical_cells_deleted"] == 3


def test_reset_flops_tied_to_reset_value_and_removed(tmp_path):
    _, txt = run(tmp_path)
    assert "_tapA_" not in txt and "_tapC_" not in txt and "_key_" not in txt
    assert re.search(r"assign tapA_q\s+= 1'b0;", txt)  # dfrtp: reset value 0
    assert re.search(r"assign tapC_q\s+= 1'b1;", txt)  # dfstp: set value 1
    assert re.search(r"assign \\u_crypto\.key_q\[3\]\s+= 1'b0;", txt)  # key masked in scan mode


def test_no_reset_unscanned_flop_becomes_free_input_with_unobserved_d(tmp_path):
    man, txt = run(tmp_path)
    assert man["free_init_x_flops"] == 2  # _tapB_ (negedge tck) and _sck_
    m = re.search(r"_tapB_ \((.*?)\);", txt, re.S)
    assert (
        m and ".D(tapB_q )" in m.group(1) and ".Q(tapB_q)" in m.group(1)
    )  # D = own Q: unobserved, and not mergeable


def test_hold_masked_flop_keeps_q_and_drops_d(tmp_path):
    _, txt = run(tmp_path)
    m = re.search(r"_s1_ \((.*?)\);", txt, re.S)
    assert m and ".D(1'b0)" in m.group(1) and "sync_q[0][0]" in m.group(1)
    assert ".D(d_i)" in re.search(r"_s2_ \((.*?)\);", txt, re.S).group(
        1
    )  # an ordinary scan flop is untouched


def test_physical_cells_are_deleted(tmp_path):
    _, txt = run(tmp_path)
    assert "FILLER_1" not in txt and "TAP_1" not in txt and "ANTENNA_1" not in txt


def test_keep_unscanned_leaves_them_as_ordinary_flops(tmp_path):
    man, txt = run(tmp_path, keep_unscanned=True)
    assert "_tapA_" in txt and "_key_" in txt
    assert man["unscanned_applied"] is False


def test_full_scan_mode_excludes_only_the_key(tmp_path):
    man, txt = run(tmp_path, full_scan=True)
    assert (
        man["crypto_key_flops"] == 1 and man["tck_flops"] == 0 and man["other_unscanned_flops"] == 0
    )
    assert "_tapA_" in txt


def test_cut_wrapper_ties_constants_and_passes_the_rest():
    ports = mk_cut.read_ports(NETLIST, "soc_top")
    w = mk_cut.wrapper("soc_top", ports, {"tck_i": 0})
    assert "module cut_top(scan_clk_i, clk_i, d_i, q_o);" in w
    assert "wire tck_i = 1'b0;" in w and "soc_top u_dut(" in w
    with pytest.raises(SystemExit):
        mk_cut.wrapper("soc_top", ports, {"nope": 1})


def test_bbox_stub_resolves_parameter_widths(tmp_path):
    hdr = tmp_path / "m.v"
    hdr.write_text(
        "module sram(clk0, addr0, dout0);\n parameter ADDR_WIDTH = 10 ;\n parameter DATA_WIDTH = 32 ;\n"
        " inout vccd1;\n input clk0;\n input [ADDR_WIDTH-1:0] addr0;\n output [DATA_WIDTH-1:0] dout0;\nendmodule\n"
    )
    stub = mk_cut.bbox_stub(hdr, "sram")
    assert (
        "(* blackbox *)" in stub and "input [9:0] addr0;" in stub and "output [31:0] dout0;" in stub
    )
    assert "vccd1" not in stub


def test_dce_drops_logic_that_reaches_no_output_or_flop_d():
    blif = (
        ".model m\n.inputs a b\n.outputs y\n.names a b y\n11 1\n.names a dead\n1 1\n"
        ".latch y q re clk 2\n.names q n\n0 1\n.end\n"
    )
    out, kept, dropped, unmodelled, undriven = mk_cut.dce_blif(blif)
    assert (
        dropped == 2 and kept == 1 and ".names a dead" not in out and ".latch y q re clk 2" in out
    )
    assert unmodelled == [] and undriven == []
    o3 = mk_cut.dce_blif(blif.replace(".outputs y", ".outputs y u.clk_i"))
    assert o3[4] == ["u.clk_i"] and ".outputs y\n" in o3[0]
    out2 = mk_cut.dce_blif(
        blif.replace(".end", ".gate sky130_fd_sc_hd__sdlclkp_4 A=a GCLK=g\n.end")
    )
    assert out2[3] == ["sky130_fd_sc_hd__sdlclkp_4"] and ".gate" not in out2[0]
    assert json.dumps(out)


# ---- the fabric cut model of run_rung.sh -------------------------------------------------------------------------------------

STUB_PY = """#!/usr/bin/env bash
# stands in for python3: records "script arg arg ..." one call per line, runs nothing
printf '%s\\n' "$*" >> "$STUB_LOG"
"""


def fabric_calls(tmp_path):
    """Run `run_rung.sh fabric` with every Python step stubbed; returns {script name: argument list} of the calls."""
    stub = tmp_path / "stub_py"
    stub.write_text(STUB_PY)
    stub.chmod(0o755)
    out = tmp_path / "fabric"
    (out / "q").mkdir(parents=True)
    (out / "q" / "metrics.json").write_text("{}")  # the capped Quaigh step is up to date
    log = tmp_path / "calls.log"
    r = subprocess.run(
        ["bash", str(ATPG_DIR / "run_rung.sh"), "fabric"],
        env={
            "PATH": "/usr/bin:/bin",
            "W": str(tmp_path),
            "PY": str(stub),
            "STUB_LOG": str(log),
            "FAB_NL": str(tmp_path / "nl.v"),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, r.stderr
    calls = {}
    for ln in log.read_text().splitlines():
        words = ln.split()
        calls[Path(words[0]).name] = words[1:]
    return calls


def test_fabric_cut_keeps_scan_rst_ni_a_primary_input(tmp_path):
    cut = fabric_calls(tmp_path)["mk_cut.py"]
    consts = [cut[i + 1] for i, a in enumerate(cut) if a == "--const"]
    assert set(consts) == {"scan_mode_i=1", "scan_en_i=0", "trst_ni=0", "tck_i=0"}
    assert not any("scan_rst_ni" in a for a in cut)


def test_scan_rst_ni_is_not_a_default_cut_constant():
    assert "scan_rst_ni" not in pattern_map.DEFAULT_CONSTS
    assert "scan_rst_ni" not in audit_graph.ROOT_CONSTS


def test_cut_wrapper_leaves_an_unlisted_pin_as_a_port():
    ports = mk_cut.read_ports(NETLIST, "soc_top")
    w = mk_cut.wrapper("soc_top", ports, {"tck_i": 0})
    assert "module cut_top(scan_clk_i, clk_i, d_i, q_o);" in w
    cls = pattern_map.classify_pi(
        "scan_rst_ni",
        clocks=(),
        consts={"tck_i": 0},
        blackboxes={},
        top_inputs={"scan_rst_ni"},
        scan_in_re=re.compile(r"^scan_in_i\[(\d+)\]$"),
        clock_hits={},
    )
    assert cls["kind"] == "pin" and cls["port"] == "scan_rst_ni"


# ---- the wipe-done (scan-entry) flops are tied 1 -----------------------------------------------------------------------------

WIPE_NETLIST = r"""module soc_top (clk_i, d_i, q_o);
 input clk_i;
 input d_i;
 output q_o;
 sky130_fd_sc_hd__dfxtp_1 _w1_ (.CLK(clk_i), .D(d_i), .Q(\u_crypto.scan_s1_q ));
 sky130_fd_sc_hd__dfxtp_1 _w2_ (.CLK(clk_i), .D(d_i), .Q(\u_crypto.scan_s2_q ), .Q_N(w2_n));
 sky130_fd_sc_hd__dfrtp_1 _wp_ (.CLK(clk_i), .D(d_i), .RESET_B(rstn), .Q(\u_crypto.scan_prev_q ));
 sky130_fd_sc_hd__dfxtp_1 _key_ (.CLK(clk_i), .D(d_i), .Q(\u_crypto.key_q[3] ));
endmodule
"""
WIPE_QRX = r"u_crypto\.scan_(s1|s2|prev)_q$"


def test_wipe_done_flops_are_tied_to_one(tmp_path):
    man, txt = run(tmp_path, WIPE_NETLIST, key_qrx=KEY, hold_mask=False, tie1_qrx=WIPE_QRX)
    for q in ("scan_s1_q", "scan_s2_q", "scan_prev_q"):
        assert re.search(rf"assign \\u_crypto\.{q}\s+= 1'b1;", txt), q
    assert re.search(r"assign w2_n\s+= 1'b0;", txt)  # an inverted output follows the tie
    assert re.search(r"assign \\u_crypto\.key_q\[3\]\s+= 1'b0;", txt)  # the key stays 0
    assert (
        man["tied_one_flops"] == 3
        and man["crypto_key_flops"] == 4
        and man["other_unscanned_flops"] == 0
    )


def test_without_tie1_qrx_nothing_is_tied_one(tmp_path):
    man, txt = run(tmp_path, WIPE_NETLIST, key_qrx=KEY, hold_mask=False)
    assert man["tied_one_flops"] == 0 and man["other_unscanned_flops"] == 3
    assert "= 1'b1;" not in txt


def test_fabric_rung_ties_the_wipe_done_flops_one(tmp_path):
    prep = fabric_calls(tmp_path)["netlist_prep.py"]
    assert prep.count("--tie1-qrx") == 1
    rx = re.compile(prep[prep.index("--tie1-qrx") + 1])
    for q in ("u_crypto.scan_s1_q", "u_crypto.scan_s2_q", "u_crypto.scan_prev_q"):
        assert rx.search(q), q
    for q in ("u_crypto.key_q[3]", "u_crypto.scan_s1_q_x", "u_crypto.scan_s3_q"):
        assert not rx.search(q), q


def test_lockup_latch_becomes_a_buffer(tmp_path: Path) -> None:
    """The dlxtp of an MBIST crossing turns into a buffer D -> X; another latch is left alone."""
    latch = (
        " sky130_fd_sc_hd__dlxtp_1 \\u_mbist.u_xing_core.u_lockup.g_bit[0].u_lat  "
        "(.D(rd0), .GATE(g), .Q(lk0));\n"
        " sky130_fd_sc_hd__dlxtp_1 other_lat (.D(rd1), .GATE(g), .Q(lk1));\n"
    )
    man, txt = run(tmp_path, NETLIST.replace("endmodule", latch + "endmodule"))
    assert man["lockup_latches_as_buffers"] == 1
    assert re.search(r"buf_1 \\u_mbist\.u_xing_core\.u_lockup\S+ \(\.A\(rd0\), \.X\(lk0\)\);", txt)
    assert "sky130_fd_sc_hd__dlxtp_1 other_lat" in txt
