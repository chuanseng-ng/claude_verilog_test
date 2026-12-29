"""Tests for the two CPU-macro placement switches of the CVT scan plugin.

Switch A (CVT_SCAN_REORDER) restitches each scan chain: falling-edge flops first, then
rising-edge flops, with the observe flops of each SRAM kept together. Switch B (CVT_OBS_PLACE)
fixes the observe flops beside their own SRAM before global placement.

The ordering and site-search procedures are plain Tcl and run under tclsh. The end-to-end
tests run OpenROAD on a toy netlist and are skipped when OpenROAD or the PDK is absent.

Doc: tm:pd:sky130-soc-plugin-librelane-cvt-tcl-scan-insert
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PLUGIN_DIR = ROOT / "pnr" / "sky130" / "soc" / "plugin"
TCL_DIR = PLUGIN_DIR / "librelane_plugin_cvt_sky130" / "tcl"
ORDER_TCL = TCL_DIR / "scan_order.tcl"
SCAN_TCL = TCL_DIR / "scan_insert.tcl"
SITES_TCL = TCL_DIR / "obs_sites.tcl"
PLACE_TCL = TCL_DIR / "obs_place.tcl"
STEP_PY = PLUGIN_DIR / "cvt_scan_step.py"
CPU_CFG = ROOT / "pnr" / "sky130" / "cpu" / "config.json"
SOC_CFG = ROOT / "pnr" / "sky130" / "soc" / "config_rccal.json"

TCLSH = shutil.which("tclsh")
needs_tclsh = pytest.mark.skipif(TCLSH is None, reason="needs tclsh")

OPENROAD = Path(
    os.environ.get(
        "CVT_SCAN_OPENROAD",
        "/nix/store/hgqrwa4687mf7n0y2x6lcgx1kj42sfga-openroad-26Q2/bin/openroad",
    )
)
PDK_REF = Path.home() / ".ciel/ciel/sky130/versions/0fe599b2afb6708d281543108caf8310912f54af"
HD = PDK_REF / "sky130A/libs.ref/sky130_fd_sc_hd"
SRAM_LEF = PDK_REF / "sky130A/libs.ref/sky130_sram_macros/lef/sky130_sram_1kbyte_1rw1r_32x256_8.lef"
TLEF = HD / "techlef/sky130_fd_sc_hd__nom.tlef"
CELL_LEF = HD / "lef/sky130_fd_sc_hd.lef"
CELL_LIB = HD / "lib/sky130_fd_sc_hd__tt_025C_1v80.lib"
needs_openroad = pytest.mark.skipif(
    not (OPENROAD.is_file() and TLEF.is_file() and SRAM_LEF.is_file()),
    reason="needs OpenROAD 26Q2 and the sky130A PDK",
)


def _tclsh(script: str) -> str:
    """Run a Tcl script and return its standard output."""
    assert TCLSH
    r = subprocess.run([TCLSH], input=script, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and not r.stderr, r.stderr
    return r.stdout.strip()


# ------------------------------------------------------------ switch A: ordering procedure


def _order(items):
    """Run cvt_scan_order on (id, falling, observe_key, mate_key) tuples."""
    tcl = " ".join(f"{{{i} {f} {{{o}}} {{{m}}}}}" for i, f, o, m in items)
    return _tclsh(f"source {{{ORDER_TCL}}}\nputs [cvt_scan_order {{{tcl}}}]\n").split()


def _plain(name, falling=0):
    """A flop that belongs to no group."""
    return (name, falling, "", "")


MIXED = [
    _plain("r0"),
    _plain("f0", 1),
    ("o1a", 0, "k1", ""),
    ("o2a", 0, "k2", ""),
    ("o1b", 0, "k1", ""),
    ("m1a", 0, "", "k1"),
    ("m1b", 0, "", "k1"),
    _plain("r1"),
    _plain("f1", 1),
    ("o2b", 0, "k2", ""),
    ("m3", 0, "", "k3"),
]


@needs_tclsh
def test_order_puts_falling_edge_flops_first_in_tool_order():
    """Falling-edge flops come first and keep their relative order."""
    out = _order(MIXED)
    assert out[:2] == ["f0", "f1"]
    falling = {i for i, f, _o, _m in MIXED if f}
    assert not falling & set(out[2:])


@needs_tclsh
def test_order_keeps_membership_and_length():
    """The order is a permutation of the input."""
    out = _order(MIXED)
    assert sorted(out) == sorted(i for i, *_ in MIXED) and len(out) == len(MIXED)


@needs_tclsh
def test_order_keeps_observe_groups_contiguous_and_next_to_their_mates():
    """A group follows its last mate; a group with no mate stays at its first flop."""
    out = _order(MIXED)
    assert out == ["f0", "f1", "r0", "o2a", "o2b", "m1a", "m1b", "o1a", "o1b", "r1", "m3"]


@needs_tclsh
def test_order_without_groups_is_the_tool_order_split_by_edge():
    """Negative control: with no keys only the edge split moves flops."""
    items = [_plain("a"), _plain("b", 1), _plain("c"), _plain("d", 1)]
    assert _order(items) == ["b", "d", "a", "c"]


# ------------------------------------------------------------ switch B: site search procedure


def _sites(target, n, rows, obstacles, width=20, gap=4):
    """Run cvt_pick_sites and return [(x, y)]."""
    row_t = " ".join("{" + " ".join(map(str, r)) + "}" for r in rows)
    obs_t = " ".join("{" + " ".join(map(str, o)) + "}" for o in obstacles)
    out = _tclsh(
        f"source {{{SITES_TCL}}}\n"
        f"foreach s [cvt_pick_sites {target[0]} {target[1]} {n} {width} {gap} "
        f"{{{row_t}}} {{{obs_t}}}] {{ puts $s }}\n"
    )
    return [tuple(int(v) for v in line.split()[:2]) for line in out.splitlines()]


# rows as {x0 y0 x1 height site_width orient}
ROWS = [(0, y, 400, 10, 2, "N") for y in range(0, 100, 10)]


@needs_tclsh
def test_sites_are_on_rows_and_sites_free_and_near_the_target():
    """Sites snap to the site grid, avoid obstacles and do not overlap one another."""
    obstacles = [(90, 50, 130, 60)]
    got = _sites((101, 52), 6, ROWS, obstacles)
    assert len(got) == 6 == len(set(got))
    for x, y in got:
        assert x % 2 == 0 and y % 10 == 0 and 0 <= x <= 380
        assert not (y == 50 and x < 134 and x + 20 > 86), "overlaps the obstacle or its gap"
    for i, (x, y) in enumerate(got):
        for x2, y2 in got[i + 1 :]:
            assert abs(y - y2) >= 20 or abs(x - x2) >= 24, "too close to another chosen site"
    assert max(abs(x - 101) + abs(y - 52) for x, y in got) < 80


@needs_tclsh
def test_sites_fail_loudly_when_the_rows_are_full():
    """Too few free sites is an error, not a partial answer."""
    with pytest.raises(AssertionError, match="no free site"):
        _sites((0, 0), 3, [(0, 0, 40, 10, 2, "N")], [])


# ------------------------------------------------------------ plugin wiring and configs


def test_step_declares_both_switches_off_by_default():
    """Both switches default to False, and switch B is a gated step before global placement."""
    src = STEP_PY.read_text()
    for var in ("CVT_SCAN_REORDER", "CVT_OBS_PLACE"):
        decl = re.findall(rf'Variable\(\s*"{var}",\s*bool,.*?default=(\w+)', src, re.S)
        assert decl == ["False"], var
    assert "config_vars = Classic.config_vars + [_OBS_PLACE_VAR, _CAPTURE_PLACE_VAR]" in src
    assert '"CVT.PlaceObserveFlops": ["CVT_OBS_PLACE"]' in src
    assert "GlobalPlacement)" in src


def test_cpu_config_turns_on_a_and_leaves_b_off():
    """The CPU macro reorders its chains; the placement switch is present and off."""
    cpu = json.loads(CPU_CFG.read_text())
    assert cpu["CVT_SCAN_REORDER"] is True
    assert cpu["CVT_OBS_PLACE"] is False
    assert len(cpu["CVT_SCAN_OBSERVE_GROUPS"]) == 2


def test_soc_config_sets_neither_switch():
    """The SoC flow is unchanged."""
    soc = json.loads(SOC_CFG.read_text())
    assert not [k for k in soc if k.startswith(("CVT_SCAN_REORDER", "CVT_OBS_PLACE"))]


def test_cpu_group_regexes_cover_the_observe_and_capture_register_names():
    """Each regex pair captures the same key from an observe net and from its capture register."""
    groups = json.loads(CPU_CFG.read_text())["CVT_SCAN_OBSERVE_GROUPS"]
    names = [
        (
            "u_core.u_dcache.gen_data_sram[2].u_data_obs.obs_q[0]",
            "u_core.u_dcache.data_dout_r[2][31]",
        ),
        ("u_core.u_icache.u_tag_obs.obs_q[10]", "u_core.u_icache.tag_dout_r[0]"),
    ]
    for observe, mate in names:
        hits = []
        for entry in groups:
            orx, mrx = entry.split()
            o, m = re.search(orx, observe), re.search(mrx, mate)
            if o and m:
                hits.append(o.groups() == m.groups())
        assert hits == [True], (observe, mate)


# ------------------------------------------------------------ switch A end to end (OpenROAD)

TOY_FLOPS = [  # (instance, q net, falling)
    ("a0", "plain_a", False),
    ("c0", r"\u_c.tag_dout_r[0] ", False),
    ("n0", "neg_a", True),
    ("o0", r"\u_c.u_tag_obs.obs_q[0] ", False),
    ("a1", "plain_b", False),
    ("o1", r"\u_c.u_tag_obs.obs_q[1] ", False),
    ("n1", "neg_b", True),
    ("a2", "plain_c", False),
    ("c1", r"\u_c.tag_dout_r[1] ", False),
    ("a3", "plain_d", False),
]


def _toy_netlist() -> str:
    """Flops on both clock edges, with observe and capture register names."""
    wires = "".join(f"  wire {q};\n" for _i, q, _f in TOY_FLOPS)
    cells = "".join(
        f"  sky130_fd_sc_hd__dfxtp_2 {i} (.CLK({'clk_n' if f else 'clk_i'}), .D(d), .Q({q}));\n"
        for i, q, f in TOY_FLOPS
    )
    return (
        "module toy (clk_i, d, scan_en_i, scan_in_i, scan_out_o);\n"
        "  input clk_i; input d; input scan_en_i;\n"
        "  input [1:0] scan_in_i; output [1:0] scan_out_o;\n"
        "  wire clk_n;\n" + wires + "  sky130_fd_sc_hd__inv_2 ci (.A(clk_i), .Y(clk_n));\n"
        "  sky130_fd_sc_hd__conb_1 t0 (.LO(scan_out_o[0]));\n"
        "  sky130_fd_sc_hd__conb_1 t1 (.LO(scan_out_o[1]));\n" + cells + "endmodule\n"
    )


def _run_scan_insert(tmp_path, script: Path, tag: str, netlist: str, **extra):
    """Run one scan insertion script; return (process, netlist path, report path)."""
    nl_in = tmp_path / "toy.v"
    nl_in.write_text(netlist)
    nl_out, rpt = tmp_path / f"{tag}.v", tmp_path / f"{tag}.rpt"
    env = dict(os.environ)
    for k in [k for k in env if k.startswith("CVT_SCAN_")]:
        del env[k]
    env.update(
        CVT_SCAN_TOP="toy",
        CVT_SCAN_NL_IN=str(nl_in),
        CVT_SCAN_NL_OUT=str(nl_out),
        CVT_SCAN_REPORT=str(rpt),
        CVT_SCAN_LEFS=f"{TLEF} {CELL_LEF}",
        CVT_SCAN_LIBS=str(CELL_LIB),
        CVT_SCAN_CLOCKS="{clk_i clk_i 10}",
        CVT_SCAN_MAX_LENGTH="100",
        CVT_SCAN_IN_FMT="scan_in_i[%d]",
        CVT_SCAN_OUT_FMT="scan_out_o[%d]",
        CVT_SCAN_EN_NET="scan_en_i",
        CVT_SCAN_BUF_CELL="sky130_fd_sc_hd__buf_2",
        **extra,
    )
    r = subprocess.run(
        [str(OPENROAD), "-no_splash", "-exit", str(script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return r, nl_out, rpt


def _scan_insert(tmp_path, script: Path, tag: str, netlist: str = "", **extra):
    """Run one scan insertion script on the toy netlist; it must pass."""
    r, nl_out, rpt = _run_scan_insert(tmp_path, script, tag, netlist or _toy_netlist(), **extra)
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
    return nl_out.read_text(), rpt.read_text()


def _chain(netlist: str):
    """Return the instance names of the toy chain, scan-in end first."""
    pins = {
        name: dict(re.findall(r"\.(\w+)\(([^()]*)\)", body))
        for _t, name, body in re.findall(
            r"\n\s*(sky130_fd_sc_hd__sdf\w+)\s+(\S+)\s*\((.*?)\);", netlist, re.S
        )
    }
    by_scd = {p["SCD"].strip(): n for n, p in pins.items()}
    out, net = [], "scan_in_i[0]"
    while net in by_scd:
        out.append(by_scd[net])
        net = pins[out[-1]]["Q"].strip()
    assert len(out) == len(pins), "the chain does not reach every scan flop"
    last_buf = re.search(r"u_cvt_scan_out_buf_0\s*\((.*?)\);", netlist, re.S)
    assert last_buf and net in last_buf.group(1), "scan_out_o[0] is not driven by the last flop"
    return out


TOY_GROUPS = r"{^(.*)\.u_tag_obs\.obs_q\[ ^(.*)\.tag_dout_r\[}"


@needs_openroad
def test_restitched_toy_chain_has_falling_first_and_contiguous_groups(tmp_path):
    """The real Tcl script reorders the chain and keeps the same members."""
    plain, _ = _scan_insert(tmp_path, SCAN_TCL, "off")
    on, rpt = _scan_insert(
        tmp_path, SCAN_TCL, "on", CVT_SCAN_REORDER="1", CVT_SCAN_OBSERVE_GROUPS=TOY_GROUPS
    )
    before, after = _chain(plain), _chain(on)
    assert sorted(before) == sorted(after) and len(after) == len(TOY_FLOPS)
    assert set(after[:2]) == {"n0", "n1"}
    i, j = after.index("o0"), after.index("o1")
    assert abs(i - j) == 1
    assert after[min(i, j) - 1] in ("c0", "c1")
    assert "reorder=1" in rpt


@needs_openroad
def test_switch_off_is_byte_identical_to_switch_unset(tmp_path):
    """CVT_SCAN_REORDER=0 gives the same netlist and report as no switch at all."""
    unset = _scan_insert(tmp_path, SCAN_TCL, "unset")
    off = _scan_insert(
        tmp_path, SCAN_TCL, "zero", CVT_SCAN_REORDER="0", CVT_SCAN_OBSERVE_GROUPS=TOY_GROUPS
    )
    assert unset == off
    assert "reorder" not in off[1]


# ------------------------------------------------------------ chain end on a functional output


def _toy_netlist_q_on_ports() -> str:
    """The toy netlist with every Q net on a top-level output, so any last flop ends on a port."""
    text = _toy_netlist()
    for k, (_i, q, _f) in enumerate(TOY_FLOPS):
        text = text.replace(f"  wire {q};\n", "").replace(f".Q({q})", f".Q(po[{k}])")
    n = len(TOY_FLOPS)
    text = text.replace("scan_out_o);\n", "scan_out_o, po);\n")
    return text.replace("  wire clk_n;\n", f"  output [{n - 1}:0] po;\n  wire clk_n;\n")


@needs_openroad
def test_chain_end_on_a_functional_output_is_accepted(tmp_path):
    """The tool makes no scan_out_0: the step takes the chain end from the last flop."""
    r, nl_out, rpt_file = _run_scan_insert(tmp_path, SCAN_TCL, "port", _toy_netlist_q_on_ports())
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
    assert "ends on the functional output po[" in r.stdout
    netlist = nl_out.read_text()
    assert "scan_out_0" not in netlist
    # _chain also checks that scan_out_o[0] is driven from the last Q net
    order = _chain(netlist)
    assert sorted(order) == sorted(i for i, *_ in TOY_FLOPS)
    last_q = re.search(r"last_q=(\S+)", rpt_file.read_text())
    assert last_q and last_q.group(1).startswith("po[")
    assert re.search(r"output\s+\[9:0\]\s+po;", netlist), "the functional port must stay"


@needs_openroad
def test_chain_end_on_a_functional_output_is_rejected_with_reorder(tmp_path):
    """Reorder moves the tool's scan_out port, so it cannot work on a chain that has none."""
    r, nl_out, _rpt = _run_scan_insert(
        tmp_path,
        SCAN_TCL,
        "port_reorder",
        _toy_netlist_q_on_ports(),
        CVT_SCAN_REORDER="1",
        CVT_SCAN_OBSERVE_GROUPS=TOY_GROUPS,
    )
    assert r.returncode == 2, r.stdout[-4000:] + r.stderr[-4000:]
    assert "CVT-SCAN-ERROR: scan_in_0 without scan_out_0 (chain ends at po[" in r.stdout
    assert not nl_out.exists()


# Fault injection: the tool itself never drops scan_out_<k> from a chain end that has no port.
DROP_SCAN_OUT = """rename execute_dft_plan cvt_real_execute_dft_plan
proc execute_dft_plan {args} {
    cvt_real_execute_dft_plan {*}$args
    set bt [[ord::get_db_block] findBTerm scan_out_0]
    puts "TEST: dropping [$bt getName]"
    odb::dbBTerm_destroy $bt
}
source {@SCRIPT@}
"""


@needs_openroad
def test_chain_end_with_neither_scan_out_nor_output_port_is_rejected(tmp_path):
    """A lost scan_out_0 on an internal chain end is an error, not a silent skip."""
    wrapper = tmp_path / "drop_scan_out.tcl"
    wrapper.write_text(DROP_SCAN_OUT.replace("@SCRIPT@", str(SCAN_TCL)))
    r, nl_out, _rpt = _run_scan_insert(tmp_path, wrapper, "noport", _toy_netlist())
    assert "TEST: dropping scan_out_0" in r.stdout, r.stdout[-4000:]
    assert r.returncode == 2, r.stdout[-4000:] + r.stderr[-4000:]
    assert "CVT-SCAN-ERROR: scan_in_0 without scan_out_0 (chain ends at " in r.stdout
    assert not nl_out.exists()


# ------------------------------------------------------------ switch B end to end (OpenROAD)

# The placement step runs under the OpenROAD of the flow, not under the 26Q2 build of the scan step.
FLOW_OPENROAD = Path(
    os.environ.get(
        "CVT_FLOW_OPENROAD",
        "/nix/store/inai1vrrs6bi7ddbna1slygzcimi17gr-devshell-dir/bin/openroad",
    )
)
STEP_TCL = TCL_DIR / "place_observe.tcl"
needs_flow_openroad = pytest.mark.skipif(
    not (FLOW_OPENROAD.is_file() and TLEF.is_file() and SRAM_LEF.is_file()),
    reason="needs the OpenROAD of the flow and the sky130A PDK",
)

# Stands in for the LibreLane script library: load the input database, write the output database.
STUB_IO = """proc read_current_odb {} { read_db $::env(CURRENT_ODB) }
proc write_views {} { write_db $::env(SAVE_ODB) }
"""

TOY_BUILD = """
read_lef @TLEF@
read_lef @CELL_LEF@
read_lef @SRAM_LEF@
read_liberty @CELL_LIB@
read_verilog @NL@
link_design toy
initialize_floorplan -die_area {0 0 900 800} -core_area {10 10 890 790} -site unithd
make_tracks
set ram [[ord::get_db_block] findInst {u_c.u_tag_sram}]
$ram setOrient R0
$ram setLocation 200000 200000
$ram setPlacementStatus FIRM
cut_rows -halo_width_x 10 -halo_width_y 10
write_db @OUT@
exit 0
"""

TOY_PLACE = """
read_db @IN@
read_liberty @CELL_LIB@
set block [ord::get_db_block]
proc dump {tag} {
    foreach n {o0 o1 o2 o3} {
        set i [[ord::get_db_block] findInst $n]
        puts "$tag $n [$i getLocation] [$i getPlacementStatus]"
    }
}
dump BEFORE
@RELEASE@
global_placement -density 0.2 -skip_io
dump AFTER
detailed_placement
dump LEGAL
check_placement
exit 0
"""


def _openroad(tmp_path, name: str, script: str, env=None) -> str:
    """Run one script with the flow OpenROAD and return its output."""
    path = tmp_path / name
    path.write_text(script)
    r = subprocess.run(
        [str(FLOW_OPENROAD), "-no_splash", "-exit", str(path)],
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
        timeout=300,
    )
    out = r.stdout + r.stderr
    assert r.returncode == 0, out[-4000:]
    return out


def _fill(script: str, **values) -> str:
    """Replace the @NAME@ marks of a script."""
    for key, val in values.items():
        script = script.replace(f"@{key}@", str(val))
    return script


def _place_toy(tmp_path, release: str = ""):
    """Run the step script, then both placers, on a one-SRAM toy; return the positions per stage."""
    nets = "".join(f"  wire \\u_c.u_tag_obs.obs_q[{k}] ;\n" for k in range(4))
    pins = f".din0({{{', '.join(['d'] * 32)}}})"
    cells = "".join(
        f"  sky130_fd_sc_hd__dfxtp_2 o{k} (.CLK(clk_i), .D(d), .Q(\\u_c.u_tag_obs.obs_q[{k}] ));\n"
        for k in range(4)
    )
    filler = "".join(
        f"  sky130_fd_sc_hd__buf_2 b{k} (.A({'d' if k == 0 else f'w{k - 1}'}), .X(w{k}));\n"
        for k in range(60)
    )
    nl = tmp_path / "place.v"
    nl.write_text(
        "module toy (clk_i, d);\n  input clk_i; input d;\n"
        + "".join(f"  wire w{k};\n" for k in range(60))
        + nets
        + f"  sky130_sram_1kbyte_1rw1r_32x256_8 \\u_c.u_tag_sram (.clk0(clk_i), {pins});\n"
        + cells
        + filler
        + "endmodule\n"
    )
    floor, fixed = tmp_path / "floor.odb", tmp_path / "fixed.odb"
    _openroad(
        tmp_path,
        "build.tcl",
        _fill(
            TOY_BUILD,
            TLEF=TLEF,
            CELL_LEF=CELL_LEF,
            SRAM_LEF=SRAM_LEF,
            CELL_LIB=CELL_LIB,
            NL=nl,
            OUT=floor,
        ),
    )
    stub = tmp_path / "scripts" / "openroad" / "common"
    stub.mkdir(parents=True)
    (stub / "io.tcl").write_text(STUB_IO)
    step = _openroad(
        tmp_path,
        "step.tcl",
        STEP_TCL.read_text(),
        env={
            "SCRIPTS_DIR": str(tmp_path / "scripts"),
            "CVT_PROJ_TCL": str(TCL_DIR),
            "CVT_OBS_PLACE_REGEX": r"^(.*)_obs\.obs_q\[\d+\]$",
            "CURRENT_ODB": str(floor),
            "SAVE_ODB": str(fixed),
        },
    )
    assert "CVT-OBS: fixed 4 observe flops" in step
    out = _openroad(
        tmp_path,
        "place.tcl",
        _fill(TOY_PLACE, IN=fixed, CELL_LIB=CELL_LIB, RELEASE=release),
    )
    dumps = {
        tag: re.findall(rf"^{tag} (o\d) (\d+) (\d+) (\w+)$", out, re.M)
        for tag in ("BEFORE", "AFTER", "LEGAL")
    }
    assert len(dumps["BEFORE"]) == 4
    return dumps


@needs_flow_openroad
def test_openroad_placement_leaves_the_fixed_observe_flops_beside_the_sram(tmp_path):
    """Global and detailed placement do not move the fixed flops, and they stay by the SRAM."""
    dumps = _place_toy(tmp_path)
    assert dumps["BEFORE"] == dumps["AFTER"] == dumps["LEGAL"]
    for _name, x, y, status in dumps["LEGAL"]:
        assert status == "FIRM"
        # the SRAM spans x 200000..679780, y 200000..597500 (database units)
        assert not (190000 < int(x) < 689000 and 190000 < int(y) < 607000), "inside the halo"
        assert int(y) < 200000, "not beside the pin edge"


@needs_flow_openroad
def test_openroad_placement_moves_the_flops_when_they_are_not_fixed(tmp_path):
    """Negative control: with the status released to PLACED, global placement moves the flops."""
    release = "foreach n {o0 o1 o2 o3} { [$block findInst $n] setPlacementStatus PLACED }"
    dumps = _place_toy(tmp_path, release)
    assert [d[1:3] for d in dumps["BEFORE"]] != [d[1:3] for d in dumps["AFTER"]]
