"""Unit tests for tools/cdc/cdc_gate.py — the CDC gate's decision logic.

The gate is what every other CDC claim rests on, so its own logic needs to be
pinned down. The cases that matter most are the ones that would rot silently:
a waiver that stops matching, a waiver whose regex quietly widens to swallow a
new crossing, and a change to cdc_snitch's report format that makes lines stop
parsing (which would otherwise look like "zero findings").

Doc: cr:suite:test-cdc-gate
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

_GATE_PATH = Path(__file__).resolve().parents[2] / "tools" / "cdc" / "cdc_gate.py"

_spec = importlib.util.spec_from_file_location("cdc_gate", _GATE_PATH)
# Narrow the Optionals for mypy: both are None only if the path is unreadable,
# which would be a broken checkout rather than a test condition.
assert _spec is not None and _spec.loader is not None, f"cannot load {_GATE_PATH}"
cdc_gate = importlib.util.module_from_spec(_spec)
sys.modules["cdc_gate"] = cdc_gate
_spec.loader.exec_module(cdc_gate)


BASE_CFG = """
clock_domains: [clk_i, cpu_clk_i]
domain_aliases:
  cpu_gated_clk: cpu_clk_i
  gpu_gated_clk: clk_i
reset_domains: [rst_n_i, cpu_rst_n_i]
port_domains: {}
waivers: []
"""


def write(tmp_path: Path, name: str, text: str) -> Path:
    p = tmp_path / name
    p.write_text(text)
    return p


def load(tmp_path: Path, cfg_text: str = BASE_CFG):
    return cdc_gate.load_config(write(tmp_path, "cfg.yml", cfg_text))


def line(stat, name, clk, inputs, magic=False):
    """Build a cdc_snitch report line. Note the DOUBLE space when not magic —
    cdc_snitch joins an empty magic field, and the parser must tolerate it."""
    mm = "magic " if magic else " "
    return f"{stat} {mm}42 {name} clk {clk} inputs ( {inputs} )\n"


# --------------------------------------------------------------------------
# canonicalization
# --------------------------------------------------------------------------


def test_reset_port_is_not_a_domain(tmp_path):
    """The ~85% case: a flop's reset pin shows clk + the async reset port."""
    cfg = load(tmp_path)
    doms = cdc_gate.canonical_domains("1 x clk_i, 1 x rst_n_i", cfg)
    assert doms == {"clk_i"}


def test_clock_gate_output_aliases_to_its_source(tmp_path):
    cfg = load(tmp_path)
    doms = cdc_gate.canonical_domains("1 x cpu_clk_i, 18 x cpu_gated_clk", cfg)
    assert doms == {"cpu_clk_i"}


def test_bus_bits_collapse_to_one_port_domain(tmp_path):
    """A 12-bit bus must count as one domain, not twelve."""
    cfg = load(tmp_path)
    raw = ", ".join(f"1 x apb_paddr_i[{i}]" for i in range(12))
    assert cdc_gate.canonical_domains(raw, cfg) == {"PORT:apb_paddr_i"}


def test_single_bit_port_is_tagged_like_a_bus(tmp_path):
    """Regression: single-bit ports were once left untagged while multi-bit
    ones got PORT:, which made waiver domain-strings unmatchable."""
    cfg = load(tmp_path)
    doms = cdc_gate.canonical_domains("1 x clk_i, 1 x spi_miso_i", cfg)
    assert doms == {"clk_i", "PORT:spi_miso_i"}


def test_port_domains_maps_a_bus_onto_a_real_clock(tmp_path):
    cfg = load(
        tmp_path, BASE_CFG.replace("port_domains: {}", "port_domains: {apb_paddr_i: cpu_clk_i}")
    )
    doms = cdc_gate.canonical_domains("1 x apb_paddr_i[3], 4 x cpu_gated_clk", cfg)
    assert doms == {"cpu_clk_i"}


def test_genuine_two_domain_crossing_survives(tmp_path):
    """The whole point: a real crossing must NOT be canonicalized away."""
    cfg = load(tmp_path)
    doms = cdc_gate.canonical_domains("1 x clk_i, 1 x cpu_gated_clk", cfg)
    assert doms == {"clk_i", "cpu_clk_i"}


def test_alias_cycle_is_rejected(tmp_path):
    cfg = load(
        tmp_path,
        BASE_CFG.replace("  gpu_gated_clk: clk_i", "  gpu_gated_clk: clk_i\n  a: b\n  b: a"),
    )
    with pytest.raises(cdc_gate.ConfigError, match="cycle"):
        cdc_gate.canonical_domains("1 x a", cfg)


# --------------------------------------------------------------------------
# report parsing
# --------------------------------------------------------------------------


def test_parse_counts_and_resolves(tmp_path):
    cfg = load(tmp_path)
    rpt = write(
        tmp_path,
        "r.txt",
        line("OK1", "u.a", "clk_i", "1 x clk_i")
        + line("CDC", "u.s.sync_q[0]:D", "clk_i", "1 x cpu_gated_clk", magic=True)
        + line("OKX", "u.rx0:D", "clk_i", "1 x uart_rx_i")
        + line("BAD", "u.b:R", "clk_i", "1 x clk_i, 1 x rst_n_i")
        + line("BAD", "u.c:D", "clk_i", "1 x clk_i, 1 x cpu_clk_i")
        + "  tree 0 from 19482 clk clk_i name u.whatever\n",
    )
    counts, residue, unparsed = cdc_gate.parse_report(rpt, cfg)
    assert counts["OK1"] == 1 and counts["CDC"] == 1 and counts["OKX"] == 1
    assert counts["BAD"] == 2
    assert counts["RESOLVED"] == 1  # the :R reset line
    assert unparsed == []  # 'tree' lines are not classifications
    assert [r["name"] for r in residue] == ["u.c:D"]
    assert residue[0]["domains"] == "clk_i+cpu_clk_i"


def test_malformed_classification_line_is_surfaced(tmp_path):
    """If cdc_snitch's format changes, that must be loud — not silently read
    as 'no findings'."""
    cfg = load(tmp_path)
    rpt = write(tmp_path, "r.txt", "BAD this is not the expected shape\n")
    counts, residue, unparsed = cdc_gate.parse_report(rpt, cfg)
    assert counts["BAD"] == 0 and residue == []
    assert len(unparsed) == 1


# --------------------------------------------------------------------------
# waivers
# --------------------------------------------------------------------------

WAIVED_CFG = BASE_CFG.replace(
    "waivers: []",
    """
waivers:
  - id: w-exact
    kind: tool-limitation
    dest: '^u\\.qualified\\[\\d+\\]:D$'
    domains: 'clk_i+cpu_clk_i'
    reason: test
    ref: test
""",
)


def test_waiver_matches_and_clears(tmp_path):
    cfg = load(tmp_path, WAIVED_CFG)
    item = {"name": "u.qualified[3]:D", "clk": "clk_i", "domains": "clk_i+cpu_clk_i"}
    hits, unwaived = cdc_gate.apply_waivers([item], cfg)
    assert unwaived == []
    assert len(hits["w-exact"]) == 1


def test_waiver_domain_guard_blocks_a_different_crossing(tmp_path):
    """A waiver's dest regex may match, but if the crossing is between
    DIFFERENT domains than the one reviewed, it must not be absorbed."""
    cfg = load(tmp_path, WAIVED_CFG)
    item = {"name": "u.qualified[3]:D", "clk": "clk_i", "domains": "clk_i+PORT:new_port_i"}
    hits, unwaived = cdc_gate.apply_waivers([item], cfg)
    assert unwaived == [item]
    assert not hits


def test_unmatched_item_is_unwaived(tmp_path):
    cfg = load(tmp_path, WAIVED_CFG)
    item = {"name": "u.something_else:D", "clk": "clk_i", "domains": "clk_i+cpu_clk_i"}
    _, unwaived = cdc_gate.apply_waivers([item], cfg)
    assert unwaived == [item]


# --------------------------------------------------------------------------
# config validation
# --------------------------------------------------------------------------


def test_accepted_risk_without_a_bead_is_rejected(tmp_path):
    cfg_text = BASE_CFG.replace(
        "waivers: []",
        """
waivers:
  - id: risky
    kind: accepted-risk
    dest: 'x'
    reason: test
    ref: test
""",
    )
    with pytest.raises(cdc_gate.ConfigError, match="tracking bead"):
        load(tmp_path, cfg_text)


def test_unknown_waiver_kind_is_rejected(tmp_path):
    cfg_text = BASE_CFG.replace(
        "waivers: []",
        """
waivers:
  - id: w
    kind: probably-fine
    dest: 'x'
    reason: test
    ref: test
""",
    )
    with pytest.raises(cdc_gate.ConfigError, match="kind"):
        load(tmp_path, cfg_text)


def test_missing_required_field_is_rejected(tmp_path):
    """Every waiver must carry id/kind/dest/reason/ref — a waiver without a
    reference is unreviewable."""
    cfg_text = BASE_CFG.replace(
        "waivers: []",
        """
waivers:
  - id: w
    kind: tool-limitation
    dest: 'x'
    reason: test
""",
    )
    with pytest.raises(cdc_gate.ConfigError, match="'ref'"):
        load(tmp_path, cfg_text)


def test_duplicate_waiver_id_is_rejected(tmp_path):
    """Duplicate ids would make the stale-waiver report ambiguous."""
    cfg_text = BASE_CFG.replace(
        "waivers: []",
        """
waivers:
  - {id: w, kind: tool-limitation, dest: 'a', reason: t, ref: t}
  - {id: w, kind: tool-limitation, dest: 'b', reason: t, ref: t}
""",
    )
    with pytest.raises(cdc_gate.ConfigError, match="duplicate"):
        load(tmp_path, cfg_text)


def test_missing_clock_domains_is_rejected(tmp_path):
    """Without the real clock list, every port would canonicalize to PORT: and
    genuine crossings could be silently resolved away."""
    with pytest.raises(cdc_gate.ConfigError, match="clock_domains"):
        load(tmp_path, "reset_domains: []\nwaivers: []\n")


# --------------------------------------------------------------------------
# end-to-end exit status
# --------------------------------------------------------------------------


def test_main_passes_when_everything_resolves(tmp_path, capsys):
    """A report of pure modelling artifacts must exit 0."""
    cfg = write(tmp_path, "cfg.yml", BASE_CFG)
    rpt = write(tmp_path, "r.txt", line("BAD", "u.b:R", "clk_i", "1 x clk_i, 1 x rst_n_i"))
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 0
    assert "PASS" in capsys.readouterr().out


def test_main_fails_on_unwaived_crossing(tmp_path, capsys):
    """A genuine two-domain register with no waiver must exit 1."""
    cfg = write(tmp_path, "cfg.yml", BASE_CFG)
    rpt = write(tmp_path, "r.txt", line("BAD", "u.c:D", "clk_i", "1 x clk_i, 1 x cpu_clk_i"))
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 1
    assert "1 unwaived" in capsys.readouterr().out


def test_main_fails_on_stale_waiver(tmp_path, capsys):
    """A waiver that matches nothing is a failure, not a free pass — the
    crossing it covered may have been renamed out from under it."""
    cfg = write(tmp_path, "cfg.yml", WAIVED_CFG)
    rpt = write(tmp_path, "r.txt", line("OK1", "u.a", "clk_i", "1 x clk_i"))
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 1
    assert "stale waiver" in capsys.readouterr().out


def test_main_reports_usage_error_for_missing_report(tmp_path):
    """A missing report is exit 2 (usage), distinct from exit 1 (gate failed) —
    so CI can tell "tool broke" from "design is dirty"."""
    cfg = write(tmp_path, "cfg.yml", BASE_CFG)
    assert cdc_gate.main([str(tmp_path / "nope.txt"), "-c", str(cfg)]) == 2


def test_json_summary_is_written(tmp_path):
    """The machine-readable summary is what CI uploads for triage."""
    cfg = write(tmp_path, "cfg.yml", BASE_CFG)
    rpt = write(tmp_path, "r.txt", line("BAD", "u.c:D", "clk_i", "1 x clk_i, 1 x cpu_clk_i"))
    out = tmp_path / "gate.json"
    cdc_gate.main([str(rpt), "-c", str(cfg), "--json", str(out)])
    data = json.loads(out.read_text())
    assert data["pass"] is False
    assert data["unwaived"][0]["name"] == "u.c:D"


# --------------------------------------------------------------------------
# the real config must stay valid
# --------------------------------------------------------------------------


def test_repo_config_loads_and_validates():
    """Catches a typo'd regex or a missing bead in the committed config."""
    cfg = cdc_gate.load_config(_GATE_PATH.with_name("cdc_config.yml"))
    assert "clk_i" in cfg["clock_domains"]
    assert cfg["waivers"], "expected at least one committed waiver"


def test_repo_waivers_cite_symbols_and_the_current_handshake():
    """A waiver text must not go stale when a line moves or the protocol changes.

    A file-and-line citation is wrong after the next edit of that file. The
    apb_cdc_bridge handshake is 4-phase, and OpenSTA has no -datapath_only flag.
    """
    cfg = cdc_gate.load_config(_GATE_PATH.with_name("cdc_config.yml"))
    line_cite = re.compile(r"\.(sv|sdc|py|tcl):\d")
    for w in cfg["waivers"]:
        text = f"{w['reason']} {w['ref']}"
        assert not line_cite.search(text), f"waiver '{w['id']}' cites a file and line"
        assert "2-phase" not in text, f"waiver '{w['id']}' names the old handshake"
        assert "set_max_delay -datapath_only" not in text, w["id"]
    # Each symbol that a waiver cites must exist in the RTL file that it names.
    rtl = _GATE_PATH.parents[2] / "rtl" / "soc"
    for name, symbol in (
        ("async_axi_fifo.sv", "rst_both_n"),
        ("apb_cdc_bridge.sv", "rst_both_n"),
        ("apb_cdc_bridge.sv", "resp_prdata_q"),
        ("apb_cdc_bridge.sv", "u_m_rst_sync"),
    ):
        assert symbol in (rtl / name).read_text(encoding="utf-8"), f"{symbol} not in {name}"


# --------------------------------------------------------------------------
# required synchronisers: the positive check
# --------------------------------------------------------------------------

REQ_CFG = (
    BASE_CFG
    + """required_synchronisers:
  - id: pad-sync
    dest: '^u_x\\.u_sync\\.sync_q\\[0\\]:D$'
    reason: pad input must be synchronised
"""
)


def test_required_synchroniser_present_passes(tmp_path, capsys):
    """A CDC-classified (magic_cdc) register matching the entry satisfies it."""
    cfg = write(tmp_path, "cfg.yml", REQ_CFG)
    rpt = write(
        tmp_path, "r.txt", line("CDC", "u_x.u_sync.sync_q[0]:D", "clk_i", "1 x pad_i", magic=True)
    )
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 0
    assert "PASS" in capsys.readouterr().out


def test_required_synchroniser_absent_fails(tmp_path, capsys):
    """If the synchroniser register is gone from the CDC class the gate must go red, even though
    nothing is BAD and no waiver is stale."""
    cfg = write(tmp_path, "cfg.yml", REQ_CFG)
    rpt = write(tmp_path, "r.txt", line("OK1", "u_x.other:D", "clk_i", "1 x clk_i"))
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 1
    assert "pad-sync" in capsys.readouterr().out


def test_required_synchroniser_not_satisfied_by_a_raw_sample(tmp_path):
    """A bypassed synchroniser leaves a lone flop sampling the pad: classified OKX, which the BAD
    machinery alone never fails.  An OKX register of the same name must NOT satisfy the entry."""
    cfg = write(tmp_path, "cfg.yml", REQ_CFG)
    rpt = write(tmp_path, "r.txt", line("OKX", "u_x.u_sync.sync_q[0]:D", "clk_i", "1 x pad_i"))
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 1


def test_required_synchroniser_in_json_summary(tmp_path):
    cfg = write(tmp_path, "cfg.yml", REQ_CFG)
    rpt = write(tmp_path, "r.txt", line("OK1", "u_x.other:D", "clk_i", "1 x clk_i"))
    out = tmp_path / "gate.json"
    cdc_gate.main([str(rpt), "-c", str(cfg), "--json", str(out)])
    data = json.loads(out.read_text())
    assert data["pass"] is False
    assert data["missing_synchronisers"] == ["pad-sync"]


def test_required_synchroniser_missing_field_is_rejected(tmp_path):
    bad = BASE_CFG + "required_synchronisers:\n  - id: x\n    dest: 'a'\n"
    with pytest.raises(cdc_gate.ConfigError):
        load(tmp_path, bad)


def test_repo_config_requires_both_i2c_pad_synchronisers():
    """The committed config must keep guarding both I2C pad synchronisers."""
    cfg = cdc_gate.load_config(_GATE_PATH.with_name("cdc_config.yml"))
    ids = {rs["id"] for rs in cfg["required_synchronisers"]}
    assert {"i2c-scl-pad-sync", "i2c-sda-pad-sync"} <= ids


# --- latch-launched synchronisers: cdc_snitch counts input PINS, so a latch (E and D)
# or any 2-input logic in front of a magic_cdc stage classifies "BAD magic", never CDC.
LATCH_REQ_CFG = (
    BASE_CFG
    + """required_synchronisers:
  - id: latch-sync
    dest: '^u_x\\.u_sync\\.sync_q\\[0\\]:D$'
    latch_launched: true
    reason: latch-launched handshake synchroniser
"""
)


def test_latch_launched_bad_magic_satisfies_an_opted_in_entry(tmp_path, capsys):
    cfg = write(tmp_path, "cfg.yml", LATCH_REQ_CFG)
    rpt = write(
        tmp_path,
        "r.txt",
        line("BAD", "u_x.u_sync.sync_q[0]:D", "clk_b", "2 x clk_a", magic=True),
    )
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 0, capsys.readouterr().out


def test_bad_magic_does_not_satisfy_an_entry_that_did_not_opt_in(tmp_path):
    cfg = write(tmp_path, "cfg.yml", REQ_CFG)
    rpt = write(
        tmp_path,
        "r.txt",
        line("BAD", "u_x.u_sync.sync_q[0]:D", "clk_b", "2 x clk_a", magic=True),
    )
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 1


def test_latch_launched_entry_is_not_satisfied_by_unmarked_bad_or_okx(tmp_path):
    """Negative controls: a bypassed (attribute-less) or raw-sampled stage must still go red."""
    cfg = write(tmp_path, "cfg.yml", LATCH_REQ_CFG)
    for stat in ("BAD", "OKX"):
        rpt = write(
            tmp_path,
            f"r_{stat}.txt",
            line(stat, "u_x.u_sync.sync_q[0]:D", "clk_b", "2 x clk_a", magic=False),
        )
        assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 1


def test_latch_launched_entry_goes_red_when_the_stage_is_removed(tmp_path):
    cfg = write(tmp_path, "cfg.yml", LATCH_REQ_CFG)
    rpt = write(tmp_path, "r.txt", line("OK1", "u_x.other:D", "clk_b", "1 x clk_b"))
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 1


# --- same_domain_ok: a crossing whose two faces are one net in the analysed netlist ---------

SAME_CFG = (
    BASE_CFG
    + """required_synchronisers:
  - id: pll-bridge-req
    dest: '^u_br\\.u_req_sync\\.sync_q\\[0\\]:D$'
    same_domain_ok: true
    reason: both faces are one net
"""
)


def test_same_domain_ok_accepts_a_marked_ok1_register(tmp_path):
    cfg = write(tmp_path, "cfg.yml", SAME_CFG)
    rpt = write(
        tmp_path,
        "r.txt",
        line("OK1", "u_br.u_req_sync.sync_q[0]:D", "clk_i", "1 x clk_i", magic=True),
    )
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 0


def test_same_domain_ok_still_accepts_the_cdc_class(tmp_path):
    """When the netlist later gives the faces distinct nets, the register classifies CDC."""
    cfg = write(tmp_path, "cfg.yml", SAME_CFG)
    rpt = write(
        tmp_path,
        "r.txt",
        line("CDC", "u_br.u_req_sync.sync_q[0]:D", "cpu_clk_i", "1 x clk_i", magic=True),
    )
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 0


def test_same_domain_ok_rejects_an_unmarked_register(tmp_path):
    """Negative control: a bypassed synchroniser has no magic_cdc attribute."""
    cfg = write(tmp_path, "cfg.yml", SAME_CFG)
    rpt = write(tmp_path, "r.txt", line("OK1", "u_br.u_req_sync.sync_q[0]:D", "clk_i", "1 x clk_i"))
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 1


def test_same_domain_ok_rejects_a_renamed_register(tmp_path):
    """Negative control: the name of the entry binds. A renamed instance leaves the entry unmet."""
    cfg = write(tmp_path, "cfg.yml", SAME_CFG)
    rpt = write(
        tmp_path,
        "r.txt",
        line("OK1", "u_br2.u_req_sync.sync_q[0]:D", "clk_i", "1 x clk_i", magic=True),
    )
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 1


def test_ok1_marked_register_does_not_satisfy_an_entry_without_the_flag(tmp_path):
    cfg = write(tmp_path, "cfg.yml", SAME_CFG.replace("    same_domain_ok: true\n", ""))
    rpt = write(
        tmp_path,
        "r.txt",
        line("OK1", "u_br.u_req_sync.sync_q[0]:D", "clk_i", "1 x clk_i", magic=True),
    )
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 1


def test_repo_config_requires_the_pll_bridge_synchronisers():
    """The committed config must keep guarding the u_apb_pll_cdc synchronisers, with the
    same-domain class allowed (core_clk and pll_ref_clk are one net in the elaborated SoC)."""
    cfg = cdc_gate.load_config(_GATE_PATH.with_name("cdc_config.yml"))
    ents = {rs["id"]: rs for rs in cfg["required_synchronisers"]}
    for rid in ("apb-pll-bridge-req-sync", "apb-pll-bridge-ack-sync"):
        assert rid in ents, rid
        assert ents[rid].get("same_domain_ok") is True
        assert "u_apb_pll_cdc" in ents[rid]["dest"]


# --------------------------------------------------------------------------
# test-mode clock muxes and functional ties
# --------------------------------------------------------------------------


def test_alias_of_a_reset_domain_is_not_a_domain(tmp_path):
    """A muxed test clock of a domain that is listed as a reset gets the same treatment."""
    cfg = load(
        tmp_path,
        BASE_CFG.replace(
            "  gpu_gated_clk: clk_i", "  gpu_gated_clk: clk_i\n  tck_dft: tck_i"
        ).replace("cpu_rst_n_i]", "cpu_rst_n_i, tck_i]"),
    )
    assert cdc_gate.canonical_domains("1 x clk_i, 9 x tck_dft", cfg) == {"clk_i"}


def test_alias_of_a_clock_domain_still_counts(tmp_path):
    cfg = load(tmp_path)
    doms = cdc_gate.canonical_domains("1 x clk_i, 2 x cpu_gated_clk", cfg)
    assert doms == {"clk_i", "cpu_clk_i"}


TIE_CFG = BASE_CFG + "functional_ties: {scan_mode_i: 0, other_i: 1}\n"


def test_yosys_ties_are_empty_without_ties(tmp_path):
    assert cdc_gate.yosys_ties(load(tmp_path), "soc_top") == ""


def test_yosys_ties_remove_the_port_and_drive_the_value(tmp_path):
    cmds = cdc_gate.yosys_ties(load(tmp_path, TIE_CFG), "soc_top")
    assert cmds.startswith("hierarchy -top soc_top; proc; cd soc_top; ")
    assert "delete -input w:scan_mode_i; connect -set scan_mode_i 1'b0; " in cmds
    assert "delete -input w:other_i; connect -set other_i 1'b1; " in cmds
    assert cmds.endswith("cd ..;")


@pytest.mark.parametrize("ties", ["{'a b': 0}", "{scan_mode_i: 2}", "{clk_i: 0}"])
def test_bad_functional_tie_is_rejected(tmp_path, ties):
    with pytest.raises(cdc_gate.ConfigError, match="functional_ties"):
        load(tmp_path, BASE_CFG + f"functional_ties: {ties}\n")


def test_yosys_ties_command_line(tmp_path, capsys):
    cfg = write(tmp_path, "cfg.yml", TIE_CFG)
    assert cdc_gate.main(["--yosys-ties", "soc_top", "-c", str(cfg)]) == 0
    assert "connect -set scan_mode_i 1'b0" in capsys.readouterr().out


def test_repo_config_holds_pin_scan_mode_off_and_maps_the_muxed_tck():
    """The tie replaces the reset-domain entry, so a tie that fails shows as a port domain."""
    cfg = cdc_gate.load_config(_GATE_PATH.with_name("cdc_config.yml"))
    assert cfg["functional_ties"] == {"scan_mode_i": 0}
    assert "scan_mode_i" not in cfg["reset_domains"]
    assert cfg["domain_aliases"]["tck_dft"] == "tck_i"


# --------------------------------------------------------------------------
# guarded domains: a domain that is out of the count only for what is listed
# --------------------------------------------------------------------------

GUARD_CFG = (
    BASE_CFG.replace("cpu_rst_n_i]", "cpu_rst_n_i, tck_i]")
    + """
guarded_domains:
  tck_i:
    - {source: '^u\\.tap_scan$', reason: static}
"""
)


def tree(source, clk="tck_i"):
    return f"  tree 42 from 7 clk {clk} name {source}\n"


def run_guard(tmp_path, report, cfg_text=GUARD_CFG):
    cfg = load(tmp_path, cfg_text)
    _counts, residue, _unparsed = cdc_gate.parse_report(write(tmp_path, "r.txt", report), cfg)
    return [(r["name"], r["domains"]) for r in residue], cdc_gate.unused_guard_entries(cfg)


LISTED = line("BAD", "u.f:R", "clk_i", "1 x clk_i, 1 x tck_i") + tree("u.tap_scan")


def test_guard_permits_a_listed_source(tmp_path):
    assert run_guard(tmp_path, LISTED) == ([], [])


@pytest.mark.parametrize(
    "report",
    [
        # an unlisted TCK flip-flop mixed with functional data
        line("BAD", "u.n:D", "clk_i", "1 x clk_i, 1 x tck_i") + tree("u.data_q"),
        # a listed and an unlisted one together
        line("BAD", "u.n:D", "clk_i", "2 x tck_i") + tree("u.tap_scan") + tree("u.data_q"),
        # a lone source: the report names no flip-flop
        line("OKX", "u.n:D", "clk_i", "1 x tck_i"),
        # TCK as data from the port: no flip-flop to list
        line("BAD", "u.n:D", "clk_i", "1 x clk_i, 1 x tck_i"),
    ],
)
def test_guard_fails_an_unlisted_crossing_into_a_functional_clock(tmp_path, report):
    residue, _unused = run_guard(tmp_path, LISTED + report)
    assert residue == [("u.n:D", "clk_i+tck_i")]


@pytest.mark.parametrize(
    "report",
    [
        line("OKX", "u.r:D", "tck_i", "1 x clk_i"),
        line("BAD", "u.r:D", "tck_i", "1 x clk_i, 1 x tck_i"),
    ],
)
def test_guard_fails_a_functional_value_read_by_the_guarded_clock(tmp_path, report):
    residue, _unused = run_guard(tmp_path, LISTED + report)
    assert residue == [("u.r:D", "clk_i+tck_i")]


@pytest.mark.parametrize(
    "report",
    [
        line("CDC", "u.s:D", "tck_i", "1 x clk_i", magic=True),
        line("CDC", "u.s:D", "clk_i", "1 x tck_i", magic=True),
        line("BAD", "u.s:D", "tck_i", "1 x clk_i, 1 x tck_i", magic=True),
    ],
)
def test_guard_does_not_restrict_a_magic_cdc_synchroniser(tmp_path, report):
    assert run_guard(tmp_path, LISTED + report) == ([], [])


def test_guard_dest_narrows_an_entry(tmp_path):
    cfg_text = GUARD_CFG.replace("reason: static}", "reason: static, dest: '^u\\.f:'}")
    other = line("BAD", "u.n:D", "clk_i", "1 x clk_i, 1 x tck_i") + tree("u.tap_scan")
    residue, _unused = run_guard(tmp_path, LISTED + other, cfg_text)
    assert residue == [("u.n:D", "clk_i+tck_i")]


def test_guard_permits_a_lone_source_only_into_the_named_register(tmp_path):
    cfg_text = (
        GUARD_CFG + "    - {source: '^\\(lone\\)$', dest: '^u\\.sync:D$', reason: synchroniser}\n"
    )
    report = (
        LISTED
        + line("OKX", "u.sync:D", "clk_i", "1 x tck_i")
        + line("OKX", "u.n:D", "clk_i", "1 x tck_i")
    )
    residue, unused = run_guard(tmp_path, report, cfg_text)
    assert residue == [("u.n:D", "clk_i+tck_i")]
    assert unused == []


def test_guard_lone_source_entry_needs_a_destination(tmp_path):
    with pytest.raises(cdc_gate.ConfigError, match="without a 'dest'"):
        load(tmp_path, GUARD_CFG + "    - {source: '.*', reason: too wide}\n")


def test_guard_maps_a_muxed_clock_of_the_guarded_domain(tmp_path):
    cfg_text = GUARD_CFG.replace(
        "  gpu_gated_clk: clk_i", "  gpu_gated_clk: clk_i\n  tck_dft: tck_i"
    )
    report = line("BAD", "u.n:D", "clk_i", "1 x clk_i, 1 x tck_dft") + tree("u.data_q", "tck_dft")
    residue, _unused = run_guard(tmp_path, LISTED + report, cfg_text)
    assert residue == [("u.n:D", "clk_i+tck_i")]


def test_guard_entry_that_permits_nothing_fails_the_gate(tmp_path, capsys):
    cfg = write(tmp_path, "cfg.yml", GUARD_CFG)
    rpt = write(tmp_path, "r.txt", line("OK1", "u.a", "clk_i", "1 x clk_i"))
    assert cdc_gate.main([str(rpt), "-c", str(cfg)]) == 1
    assert "tck_i: ^u\\.tap_scan$" in capsys.readouterr().out


def test_guard_of_a_counted_domain_is_rejected(tmp_path):
    with pytest.raises(cdc_gate.ConfigError, match="reset_domains"):
        load(tmp_path, BASE_CFG + "guarded_domains: {tck_i: []}\n")


def test_repo_config_guards_tck_for_the_two_static_tap_controls_only():
    cfg = cdc_gate.load_config(_GATE_PATH.with_name("cdc_config.yml"))
    assert [(e["source"], e.get("dest")) for e in cfg["guarded_domains"]["tck_i"]] == [
        (r"^(u_dft_ctrl\.tap_scan|dft_scan_mode)$", None),
        (r"^u_dft_ctrl\.tap_rst_assert$", None),
        (r"^\(lone\)$", r"^u_crypto\.scan_s1_q:D$"),
    ]
