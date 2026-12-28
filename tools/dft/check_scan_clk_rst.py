#!/usr/bin/env python3
"""Gate: in scan mode every flop is clocked from a port and every async reset is tester-controlled.

Bead claude_verilog_test-j41m.2 (DFT Stage 1a), Doc: tm:ch:dft-architecture:14-stage-1a-implementation-record-bead-j41m2-scan-ready-fabric-rtl.

usage: check_scan_clk_rst.py design.json [--top soc_top] [--scan-mode scan_mode_i] [--expect-gates N]
                             [--models cells.v ...]
       check_scan_clk_rst.py --netlist soc_top_sv2v.v [...]   # runs yosys itself (needs yosys on PATH)

Input is a Yosys JSON of the FLATTENED, `proc`-ed design (no techmap, so $adff/$dff/$dlatch/$mux
survive). For every sequential cell it traces the fan-in cone of

  * ARST (async reset/set) of every $adff/$dffsr/$adlatch-class cell, and
  * CLK (or EN for a latch) of every sequential cell,

backwards through combinational cells and applies the scan-mode rules:

  RESET  a path is CONTROLLED if it ends at a primary input (a pin: the tester drives it), a
         constant, or a $mux whose select is the scan-mode port (the override: in scan mode that
         mux delivers the scan reset). It is a VIOLATION if it ends at the output of ANY
         sequential cell (a flop, latch or memory): that reset toggles while the chains shift.
  CLOCK  a path is CONTROLLED if it passes a $mux whose select is the scan-mode port (the
         test-clock bypass), or ends at a $dlatch whose D input depends on the scan-mode port (the
         clock-gate latch, whose enable is forced by test_en = scan_mode). It is a VIOLATION if it
         ends at a sequential cell output (a flop-generated clock), or at a primary input without
         having passed a scan-mode mux (a flop on a functional clock root in scan mode).

TAP DOMAIN (bead claude_verilog_test-j41m.3, DFT Stage 1b). With --tap-prefix PFX (repeatable) every
sequential cell whose flattened name starts with "PFX." is a TAP-domain flop: by decision N4 it is on no scan
chain, so it is NOT held to the rules above. It is held to its own:

  * its CLK (latch EN) cone ends at the tck port and nowhere else (no mux, no flop-generated clock);
  * its async reset cone ends at the trst port, or at a TAP-domain "reset synchroniser" flop whose own
    async reset cone ends directly at the trst port (so nothing functional, no rst_n_i, no PLL/PMU reset,
    can reset or disturb the TAP, and a TAP flop cannot be reset by another TAP flop in a loop).
Everything outside the TAP is still held to the original rules, which also makes any path from a TAP flop
into a non-TAP clock or reset (other than through the scan-mode mux) a violation.

--scan-mode-net NAME names the flattened scan-mode NET (e.g. u_dft_ctrl.scan_mode_o) instead of the port,
for a design where scan mode is the OR of a pin and the TAP. The net's fan-in must contain BOTH the
--scan-mode port (the 1a pin leg) and at least one TAP-domain flop, so removing either leg fails.
--tap-allowed-nets NET (repeatable) lists the ONLY nets by which TAP-domain logic may drive non-TAP logic or an
output port; an undeclared TCK-domain crossing fails. It backs the `tck_i` entry in tools/cdc/cdc_config.yml.
--expect-tap-flops N fails if fewer than N TAP-domain flops are found (renamed/optimised-away guard).
--expect-reset-sync SYNC=CONSUMER (repeatable; bead claude_verilog_test-j41m.11) names one `cdc_reset_sync` chain on the
trst port and the logic it must reset, both as flattened instance-name prefixes, e.g.
`u_dft_ctrl.u_sw_rst=u_dft_ctrl.u_clk_sw`. Each chain is identified independently, by hierarchy, on this netlist (it has
had no opt_merge, so two structurally identical chains stay two; cdc_snitch's flow merges them and cannot tell them apart):

  * at least --reset-sync-min-flops (default 2) flops under SYNC, each with an async reset cone that is exactly the trst
    port and a clock cone that is exactly the tck port (a removed, bypassed, renamed or re-clocked chain fails and is named);
  * at least one sequential cell under CONSUMER (outside every declared SYNC) has an input cone ending at a flop of that
    SYNC, i.e. the consumer really is reset by this synchroniser and not by another chain;
  * the trst port reaches NO sequential cell outside the declared SYNC chains through combinational logic alone. This closes
    the TAP rule above, which accepts a TAP flop reset straight from the trst port, so a bypassed synchroniser passed.

BLOCK MODE (bead claude_verilog_test-j41m.4, the CPU hard macro). A hard macro has no test-clock mux of its own: the
parent (soc_top) muxes the test clock onto the macro's clock pin, so inside the macro "scan mode" is invisible on the clock
path and a flop clocked straight from the clock pin is correct. Three options express that:

  --clock-port PORT  (repeatable) a port that IS the block's clock root; a clock cone ending there needs no scan-mode mux
                     (every other port, and every flop-generated clock, is still a violation);
  --max-async-pins N fails if more than N async reset/set pins exist (0 for the macro: all its resets are the synchronous
                     rst_n_i that the parent already forces, so there is nothing for a reset mux to override);
  --expect-seq-min N fails if fewer than N sequential cells are found (a renamed/blackboxed block cannot pass vacuously);
  --all-latches-need-scan-mode  EVERY $dlatch must have scan_mode in its D cone, whether or not it clocks a traced flop.
                     Needed because the ASAP7 macro's clock gates clock only SRAM macros (models, not sequential cells),
                     so the clock-cone walk never reaches them and would pass vacuously;
  --expect-latches-min N  fails if fewer than N $dlatch cells exist (10 in the ASAP7 macro: 5 gates per cache).

CLOCK-GATE TE FORCE (bead claude_verilog_test-j41m.16). Every clock-gate latch the checker reaches (in a flop's clock cone, or
any latch with --all-latches-need-scan-mode) must be FORCED OPEN by scan mode, not merely mention it: with scan mode = 1 and
every other input unknown, the latch D input must evaluate to 1 (three-valued propagation through the enable cone, see
`tv`). That catches a test-enable pin that is tied 0, floating, driven by a functional register, inverted, ANDed with
a functional term, or missing from the cell altogether (plain dlclkp: a gate with no TE pin), and it works the same on the
Sky130 sdlclkp, the ASAP7 ICG and the behavioural rv32i_clock_gate, because all three flatten to the same $dlatch + AND.
A finding names the gate INSTANCE. --waive-clock-gate PREFIX (repeatable) accepts a documented exception by flattened
instance-name prefix; a waiver that matches no gate fails (stale).

PIN SCAN MODE WITH SCANNED TAP FLOPS. In pin scan mode (the --scan-mode PORT = 1) the TCK domain runs on the pin
test clock and reset, and its flops hold scanned data. These options prove that nothing that data can reach moves
a control of the SoC. All of them evaluate the netlist with the pin at 1 and every other input unknown.

  --tap-clock-mux-port PORT  the pin that selects the TCK-domain test clock and reset. With it, a cell under
                     --tap-muxed-prefix, and a TCK-domain cell under --tck-prefix, MUST be clocked by a $mux with
                     select PORT, leg 0 the old rule (exactly --tck) and leg 1 exactly --scan-clk, and its async
                     reset must be a $mux with select PORT, leg 0 the old TAP reset rule and leg 1 exactly
                     --scan-rst. A removed or constant-select mux fails. A `@pinmux` suffix on --expect-reset-sync
                     asks the same form of that synchroniser; without the suffix the old exact rule applies.
  --pin-quiet NET    with the pin at 1, the cone of NET (through the selected mux legs) must reach no sequential
                     cell: NET follows pins and constants only.
  --pin-contained PREFIX  (repeatable) the sequential cells under PREFIX, every --tck-prefix TCK-domain cell and the
                     memories they write are SOURCES of scanned data. With the pin at 1 no source may reach a clock,
                     latch-enable, latch-data or async set/reset pin of any sequential cell, an input of a hard macro,
                     or an output port not named by --pin-contained-port. It may reach flip-flop data pins (they are
                     observed by scan). --pin-contained-sink PREFIX names unscanned cells whose data pins count too.
  --pin-lockup PREFIX  every latch under PREFIX is a lock-up latch on the TCK-to-core crossing: transparent with the
                     pin at 0, and with the pin at 1 closed while --scan-clk is high and open while it is low. Its
                     data pin may carry scanned data. --expect-lockup-bits N fails if fewer latch bits are found.

Exit 0 only if there are no violations AND (with --expect-gates) the number of scan-mode muxes
found is at least N, so that a design in which the muxes were optimised away or renamed cannot
pass vacuously. A cell type with no definition (a library cell or hard macro the netlist instantiates
but does not define) also fails, because its outputs cannot be traced; give it a model with --models
(tools/dft/asap7_cell_models.v for the ASAP7 SoC netlist). Negative controls (run by
tb/tests/test_dft_scan_check.py): replacing the muxes with wires makes this fail.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SEQ_PREFIXES = (
    "$dff",
    "$adff",
    "$sdff",
    "$aldff",
    "$dffsr",
    "$dlatch",
    "$adlatch",
    "$sr",
    "$mem",
    "$dffe",
    "$sdffe",
    "$adffe",
)
ASYNC_PORTS = {"ARST": "arst", "ALOAD": "aload", "SET": "set", "CLR": "clr"}


def is_seq(t):
    return t.startswith(SEQ_PREFIXES)


def run_yosys(netlist, top, models=()):
    out = Path(tempfile.mkdtemp(prefix="scanchk_")) / "d.json"
    pre = "".join(f"read_verilog -sv {m}; " for m in models)
    script = (
        f"{pre}read_verilog -sv -defer {netlist}; hierarchy -top {top}; proc; flatten; opt_clean; "
        f"write_json {out}"
    )
    subprocess.run([os.environ.get("YOSYS", "yosys"), "-q", "-p", script], check=True)
    return str(out)


def load(path, top):
    d = json.load(open(path))
    mod = d["modules"][top]
    drivers = {}  # bit -> (cell name, port)
    cells = mod["cells"]
    for cname, c in cells.items():
        c.setdefault("port_directions", {})
        for port, bits in c["connections"].items():
            if c["port_directions"].get(port) == "output":
                for b in bits:
                    if isinstance(b, int):
                        drivers[b] = (cname, port)
    ports = {n: p for n, p in mod["ports"].items()}
    in_bits = {}
    for n, p in ports.items():
        if p["direction"] == "input":
            for b in p["bits"]:
                if isinstance(b, int):
                    in_bits[b] = n
    return cells, drivers, ports, in_bits


def flat_name(cname):
    # yosys `flatten` names cells "$flatten<backslash>u_a.<backslash>u_b.$procdff$12": drop the marker and the escapes
    return cname.replace("$flatten", "").replace("\\", "")


def check_reset_syncs(a, cells, ports, drivers, cell_inputs, cone_leaves, mux_form, violations):
    """--expect-reset-sync (see the module docstring). Appends to `violations`; returns the number of verified chains."""

    def fail(spec, msg):
        violations.append((spec, "reset_sync", "RESET_SYNC", msg))

    def under(cn, prefix):
        return flat_name(cn).startswith(prefix + ".")

    pairs = []
    anyclk = set()
    pinmux = set()
    for spec in a.expect_reset_sync:
        sync_p, _, cons_p = spec.partition("=")
        if cons_p.endswith("@pinmux"):
            cons_p = cons_p[: -len("@pinmux")]
            pinmux.add(sync_p)
            if not a.tap_clock_mux_port:
                fail(spec, "@pinmux needs --tap-clock-mux-port")
                continue
        if cons_p.endswith("@any"):
            # A chain in a FUNCTIONAL clock domain (the MBIST control-word FIFO's read-side reset): its clock is the
            # scan-muxed core clock and its reset input carries the scan-mode override, so the TAP-chain rules
            # "clock exactly tck, reset exactly trst" cannot hold. It is still required to be a chain on trst
            # (the reset cone must contain the trst port) that really resets its consumer.
            cons_p = cons_p[: -len("@any")]
            anyclk.add(sync_p)
        if not sync_p or not cons_p:
            fail(
                spec,
                "malformed --expect-reset-sync, expected SYNC=CONSUMER (instance-name prefixes)",
            )
            continue
        pairs.append((sync_p, cons_p))
    seq_cells = {cn: c for cn, c in cells.items() if is_seq(c["type"])}
    sync_cells = {sp: {cn for cn in seq_cells if under(cn, sp)} for sp, _ in pairs}
    all_sync = set().union(*sync_cells.values()) if sync_cells else set()

    ok = 0
    for sync_p, cons_p in pairs:
        good = set()
        for cn in sorted(sync_cells[sync_p]):
            c = seq_cells[cn]
            arst = [
                b for p in ASYNC_PORTS for b in c["connections"].get(p, []) if isinstance(b, int)
            ]
            clk = [
                b
                for b in (c["connections"].get("CLK") or c["connections"].get("EN") or [])
                if isinstance(b, int)
            ]
            if sync_p in anyclk:
                if not arst or any(a.trst not in cone_leaves(b)[0] for b in arst):
                    fail(
                        sync_p,
                        f"flop {flat_name(cn)} async reset cone does not contain port {a.trst}",
                    )
                elif not clk:
                    fail(sync_p, f"flop {flat_name(cn)} has no clock")
                else:
                    good.add(cn)
            elif sync_p in pinmux and (
                not arst
                or not all(mux_form(b, lambda x: cone_leaves(x) == ({a.trst}, set()), a.scan_rst) for b in arst)
                or not clk
                or not all(mux_form(b, lambda x: cone_leaves(x) == ({a.tck}, set()), a.scan_clk) for b in clk)
            ):
                fail(sync_p, f"flop {flat_name(cn)}: clock/reset is not the {a.tap_clock_mux_port} mux of "
                             f"{a.tck}/{a.scan_clk} and {a.trst}/{a.scan_rst}")
            elif sync_p not in pinmux and (not arst or any(cone_leaves(b) != ({a.trst}, set()) for b in arst)):
                fail(sync_p, f"flop {flat_name(cn)} async reset is not exactly port {a.trst}")
            elif sync_p not in pinmux and (not clk or any(cone_leaves(b) != ({a.tck}, set()) for b in clk)):
                fail(sync_p, f"flop {flat_name(cn)} clock is not exactly port {a.tck}")
            else:
                good.add(cn)
        chain_ok = len(good) >= a.reset_sync_min_flops
        if not chain_ok:
            fail(
                sync_p,
                f"reset synchroniser chain {sync_p}: expected at least {a.reset_sync_min_flops} flops with "
                f"async reset = port {a.trst} and clock = port {a.tck}, found {len(good)} "
                f"(chain removed, bypassed, renamed or re-clocked?)",
            )
        consumers = [cn for cn in seq_cells if under(cn, cons_p) and cn not in all_sync]
        if not consumers:
            fail(
                sync_p,
                f"consumer {cons_p} has no sequential cells (prefix wrong or optimised away?)",
            )
            chain_ok = False
        elif not any(
            cone_leaves(b)[1] & good for cn in consumers for _, b in cell_inputs(seq_cells[cn])
        ):
            fail(
                sync_p,
                f"{cons_p} is not reset from {sync_p}: no cell under it has an input cone ending at a flop "
                f"of that synchroniser",
            )
            chain_ok = False
        ok += chain_ok

    # No sequential cell outside the declared chains may be reached from the trst port by combinational logic alone.
    fanout = {}
    for cn, c in cells.items():
        for _, b in cell_inputs(c):
            fanout.setdefault(b, []).append(cn)
    seen, stack, direct = set(), [b for b in ports[a.trst]["bits"] if isinstance(b, int)], set()
    while stack:
        b = stack.pop()
        if b in seen:
            continue
        seen.add(b)
        for cn in fanout.get(b, []):
            if is_seq(cells[cn]["type"]):
                direct.add(cn)
                continue
            for pn, bits in cells[cn]["connections"].items():
                if cells[cn]["port_directions"].get(pn) == "output":
                    stack.extend(x for x in bits if isinstance(x, int))
    # One finding per instance (not per flop), so a bypass cannot bury the named-chain findings under dozens of flop lines.
    by_inst = {}
    for cn in direct - all_sync:
        inst = flat_name(cn).rsplit(".", 1)[0]
        by_inst[inst] = by_inst.get(inst, 0) + 1
    for inst, n in sorted(by_inst.items()):
        fail(
            inst,
            f"port {a.trst} reaches {n} sequential cell(s) under {inst} without a cdc_reset_sync "
            f"(synchroniser bypassed?)",
        )
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("json", nargs="?")
    ap.add_argument("--netlist")
    ap.add_argument("--top", default="soc_top")
    ap.add_argument("--scan-mode", default="scan_mode_i")
    ap.add_argument("--expect-gates", type=int, default=0)
    ap.add_argument("--max-print", type=int, default=12)
    ap.add_argument(
        "--clock-port",
        action="append",
        default=[],
        help="port that is the block's clock root (its test-clock mux is in the parent); see BLOCK MODE",
    )
    ap.add_argument(
        "--max-async-pins",
        type=int,
        default=None,
        help="fail if more async reset/set pins than this exist (BLOCK MODE: 0 for the CPU macro)",
    )
    ap.add_argument(
        "--all-latches-need-scan-mode",
        action="store_true",
        help="every $dlatch needs scan_mode in its D cone, even if it clocks no traced flop (BLOCK MODE)",
    )
    ap.add_argument(
        "--expect-latches-min",
        type=int,
        default=0,
        help="fail if fewer $dlatch cells than this exist (vacuity guard for --all-latches-need-scan-mode)",
    )
    ap.add_argument(
        "--expect-seq-min",
        type=int,
        default=0,
        help="fail if fewer sequential cells than this are found (vacuity guard)",
    )
    ap.add_argument(
        "--expect-clock-gates",
        type=int,
        default=0,
        help="fail if fewer clock-gate latches than this were checked for the scan-mode force (vacuity guard)",
    )
    ap.add_argument(
        "--waive-clock-gate",
        action="append",
        default=[],
        metavar="PREFIX",
        help="flattened instance-name prefix of a clock gate exempt from the scan-mode force rule "
        "(repeatable; a prefix matching no gate is a violation)",
    )
    ap.add_argument(
        "--tap-prefix",
        action="append",
        default=[],
        help="flattened instance-name prefix of TAP-domain cells (repeatable); see the docstring",
    )
    ap.add_argument("--tck", default="tck_i", help="TAP clock port")
    ap.add_argument("--trst", default="trst_ni", help="TAP reset port")
    ap.add_argument(
        "--scan-mode-net",
        default=None,
        help="flattened net that IS scan mode (pin OR TAP); default: the --scan-mode port",
    )
    ap.add_argument("--expect-tap-flops", type=int, default=0)
    ap.add_argument(
        "--expect-reset-sync",
        action="append",
        default=[],
        metavar="SYNC=CONSUMER",
        help="a cdc_reset_sync chain on the trst port and the logic it resets, as flattened instance "
        "prefixes (repeatable); see the docstring",
    )
    ap.add_argument(
        "--reset-sync-min-flops",
        type=int,
        default=2,
        help="minimum flops each --expect-reset-sync chain must contain (STAGES of cdc_reset_sync)",
    )
    ap.add_argument(
        "--tap-alt-clock",
        action="append",
        default=[],
        help="additional port a TAP-domain cell may be clocked by exactly (repeatable), e.g. scan_clk_i "
        "for the pin-side half of the glitch-free test-clock switch",
    )
    ap.add_argument(
        "--tap-allowed-nets",
        action="append",
        default=[],
        help="flattened net the TAP domain may drive into non-TAP logic or an output port (repeatable); "
        "anything else crossing the TAP boundary is a violation",
    )
    ap.add_argument(
        "--tck-prefix",
        action="append",
        default=[],
        help="flattened instance-name prefix of a MIXED-domain block (repeatable), e.g. the MBIST "
        "control-word FIFO: a sequential cell under it whose clock cone is EXACTLY the tck port is "
        "TAP-domain (unscanned, held to the TAP clock/reset rules); every other cell under it is "
        "checked as ordinary functional logic",
    )
    ap.add_argument(
        "--tck-sink",
        action="append",
        default=[],
        help="flattened instance-name prefix of NON-TAP cells that may read a --tck-prefix TCK-domain flop "
        "(repeatable): the pointer synchroniser and the holding register of the crossing. Any other "
        "non-TAP cell or output port whose fan-in cone contains such a flop is a violation",
    )
    ap.add_argument(
        "--expect-tck-flops",
        type=int,
        default=0,
        help="fail if fewer TCK-domain flops are found under --tck-prefix (renamed/optimised-away guard)",
    )
    ap.add_argument("--tap-clock-mux-port", default=None, metavar="PORT",
                    help="pin selecting the TCK-domain test clock and reset; see PIN SCAN MODE")
    ap.add_argument("--scan-clk", default="scan_clk_i", help="pin test clock port (leg 1 of the TCK mux)")
    ap.add_argument("--scan-rst", default="scan_rst_ni", help="pin test reset port (leg 1 of the reset mux)")
    ap.add_argument("--tap-muxed-prefix", action="append", default=[], metavar="PREFIX",
                    help="TAP-domain cells that MUST have the pin-mux clock and reset form (repeatable)")
    ap.add_argument("--pin-quiet", action="append", default=[], metavar="NET")
    ap.add_argument("--pin-contained", action="append", default=[], metavar="PREFIX")
    ap.add_argument("--pin-contained-sink", action="append", default=[], metavar="PREFIX")
    ap.add_argument("--pin-contained-port", action="append", default=[], metavar="PORT")
    ap.add_argument("--pin-lockup", action="append", default=[], metavar="PREFIX")
    ap.add_argument("--expect-lockup-bits", type=int, default=0)
    ap.add_argument(
        "--models",
        action="append",
        default=[],
        help="Verilog behavioural/blackbox models of library cells and hard macros that the "
        "netlist instantiates but does not define (e.g. tools/dft/asap7_cell_models.v)",
    )
    a = ap.parse_args()
    path = a.json or run_yosys(a.netlist, a.top, a.models)
    cells, drivers, ports, in_bits = load(path, a.top)
    netnames = json.load(open(path))["modules"][a.top].get("netnames", {})
    # A cell whose module is undefined has no port directions, so its outputs would never be traced and every
    # cone ending in it would silently look controlled. Refuse to pass on such a netlist.
    undefined = sorted(
        {
            c["type"]
            for c in cells.values()
            if not c["type"].startswith("$") and not c["port_directions"]
        }
    )
    if undefined:
        print(
            f"FAIL: cell types with no definition (outputs untraceable, result would be vacuous): "
            f"{', '.join(undefined)}; pass --models FILE defining them"
        )
        return 1
    if a.scan_mode_net:
        if a.scan_mode_net not in netnames:
            print(
                f"FAIL: scan-mode net {a.scan_mode_net} not found in the flattened netlist (renamed?)"
            )
            return 1
        sm_bits = set(b for b in netnames[a.scan_mode_net]["bits"] if isinstance(b, int))
    else:
        sm_bits = set(b for b in ports[a.scan_mode]["bits"] if isinstance(b, int))

    def in_tap(cname):
        # yosys `flatten` names cells "$flatten\u_a.\u_b.$procdff$12": drop the marker and the escapes
        n = cname.replace("$flatten", "").replace("\\", "")
        return any(n.startswith(p + ".") for p in a.tap_prefix)

    def cone_leaves(bit):
        """Terminals of the combinational fan-in cone: (input-port names, sequential cell names)."""
        ports_hit, seqs_hit, seen, stack = set(), set(), set(), [bit]
        while stack:
            b = stack.pop()
            if b in seen:
                continue
            seen.add(b)
            if b in in_bits:
                ports_hit.add(in_bits[b])
                continue
            if b not in drivers:
                continue
            cn, _ = drivers[b]
            if is_seq(cells[cn]["type"]):
                seqs_hit.add(cn)
                continue
            stack.extend(x for _, x in cell_inputs(cells[cn]))
        return ports_hit, seqs_hit

    def cell_inputs(c):
        for port, bits in c["connections"].items():
            if c["port_directions"].get(port) == "input":
                for b in bits:
                    if isinstance(b, int):
                        yield port, b

    def mux_is_scan(c):
        return c["type"] in ("$mux", "$pmux") and any(
            isinstance(b, int) and b in sm_bits for b in c["connections"].get("S", [])
        )

    gates = sum(1 for c in cells.values() if mux_is_scan(c))

    def depends_on_scan_mode(bit, seen=None):
        seen = set() if seen is None else seen
        stack = [bit]
        while stack:
            b = stack.pop()
            if b in sm_bits or vnum(b) in sm_ids():
                return True
            if b in seen or b not in drivers:
                continue
            seen.add(b)
            cn, _ = drivers[b]
            c = cells[cn]
            if is_seq(c["type"]):
                continue
            stack.extend(x for _, x in cell_inputs(c))
        return False

    # Structural hashing (value numbering) of the combinational cones. The scan-mode net is one cell
    # (e.g. dft_ctrl's `scan_mode_o = pin | tap_scan`) and the clock-gate test enable another cell with the same
    # inputs (`test_en_o = pin | tap_scan`): flatten keeps both. They are the same function of the same
    # nets, so the second IS scan mode. Two bits share a number only if they have the same cell type, the same
    # parameters and inputs with the same numbers (operands of bitwise AND/OR/XOR compared unordered), or are
    # the same bit; a leaf (port, sequential output, undriven bit) only equals itself.
    vid = {}
    vtab = {}
    _bitwise = ("$and", "$or", "$xor", "$xnor")

    def intern(key):
        return vtab.setdefault(key, len(vtab))

    def vin(c, port, i):
        bits = c["connections"].get(port, [])
        signed = str(c.get("parameters", {}).get(port + "_SIGNED", "0")).strip("0") != ""
        if i < len(bits):
            x = bits[i]
        elif signed and bits:
            x = bits[-1]
        else:
            x = "0"
        return ("c", x) if isinstance(x, str) else vid[x]

    def vnum(bit):
        stack = [bit]
        while stack:
            b = stack[-1]
            if b in vid:
                stack.pop()
                continue
            if b in in_bits or b not in drivers or is_seq(cells[drivers[b][0]]["type"]):
                vid[b] = intern(("leaf", b))
                stack.pop()
                continue
            c = cells[drivers[b][0]]
            pend = [x for _, x in cell_inputs(c) if x not in vid]
            if pend and b not in comb_seen:
                comb_seen.add(b)
                stack.extend(pend)
                continue
            for _, x in cell_inputs(c):
                vid.setdefault(
                    x, intern(("leaf", x))
                )  # combinational loop: unevaluated input = leaf
            ybits = c["connections"].get("Y", [])
            i = ybits.index(b) if b in ybits else -1
            params = tuple(sorted((k, str(v)) for k, v in c.get("parameters", {}).items()))
            if c["type"] in _bitwise and i >= 0:
                ops = tuple(sorted((repr(vin(c, "A", i)), repr(vin(c, "B", i)))))
                key = (c["type"], params, ops)
            else:
                ports_ = tuple(
                    (pn, tuple(repr(vin(c, pn, j)) for j in range(len(c["connections"][pn]))))
                    for pn in sorted(c["connections"])
                    if c["port_directions"].get(pn) == "input"
                )
                key = (c["type"], params, ports_, b if i < 0 else i)
            vid[b] = intern(key)
            stack.pop()
        return vid[bit]

    comb_seen = set()
    sm_id_cache = []

    def sm_ids():
        if not sm_id_cache:
            sm_id_cache.append({vnum(b) for b in sm_bits})
        return sm_id_cache[0]

    def make_tv(assume):
        """Three-valued evaluator: the returned function gives 0, 1 or None (unknown) for a bit, when the bits for
        which `assume(bit)` is 0 or 1 have that value. Ports, sequential outputs, undefined and unsupported cells
        are unknown, so the result is conservative: a returned value holds whatever the other inputs are."""
        memo = {}

        def tv(bit):
            if isinstance(bit, str):
                return {"0": 0, "1": 1}.get(bit)
            stack, visiting = [bit], set()
            while stack:
                b = stack[-1]
                if b in memo:
                    stack.pop()
                elif assume(b) is not None:
                    memo[b] = assume(b)
                elif b in in_bits or b not in drivers or is_seq(cells[drivers[b][0]]["type"]):
                    memo[b] = None
                else:
                    c = cells[drivers[b][0]]
                    pend = [x for _, x in cell_inputs(c) if x not in memo and assume(x) is None]
                    if pend and b not in visiting:
                        visiting.add(b)
                        stack.extend(pend)
                    else:  # all inputs known, or a combinational loop (unevaluated inputs read as unknown)
                        memo[b] = eval_cell(c, b)
            return memo.get(bit)

        def in_val(c, port, i):
            bits = c["connections"].get(port, [])
            signed = str(c.get("parameters", {}).get(port + "_SIGNED", "0")).strip("0") != ""
            if i < len(bits):
                x = bits[i]
            elif signed and bits:
                x = bits[-1]
            else:
                return 0
            if isinstance(x, str):
                return {"0": 0, "1": 1}.get(x)
            return assume(x) if assume(x) is not None else memo.get(x)

        def red(c, port, op):
            vals = [in_val(c, port, i) for i in range(len(c["connections"].get(port, [])))]
            if op == "or":
                return 1 if 1 in vals else (0 if all(v == 0 for v in vals) else None)
            return 0 if 0 in vals else (1 if all(v == 1 for v in vals) else None)

        def t_not(v):
            return None if v is None else 1 - v

        def t_and(x, y):
            return 0 if (x == 0 or y == 0) else (1 if (x == 1 and y == 1) else None)

        def t_or(x, y):
            return 1 if (x == 1 or y == 1) else (0 if (x == 0 and y == 0) else None)

        def eval_cell(c, b):
            t = c["type"]
            ybits = c["connections"].get("Y", [])
            if b not in ybits:
                return None
            i = ybits.index(b)
            if t in ("$and", "$or", "$not", "$pos", "$buf"):
                av = in_val(c, "A", i)
                if t in ("$pos", "$buf"):
                    return av
                if t == "$not":
                    return t_not(av)
                bv = in_val(c, "B", i)
                return t_and(av, bv) if t == "$and" else t_or(av, bv)
            if t in ("$reduce_or", "$reduce_bool", "$logic_not", "$reduce_and"):
                if i > 0:
                    return 0
                r = red(c, "A", "and" if t == "$reduce_and" else "or")
                return t_not(r) if t == "$logic_not" else r
            if t in ("$logic_and", "$logic_or"):
                if i > 0:
                    return 0
                ra, rb = red(c, "A", "or"), red(c, "B", "or")
                return t_and(ra, rb) if t == "$logic_and" else t_or(ra, rb)
            if t == "$mux":
                sv = in_val(c, "S", 0)
                av, bv = in_val(c, "A", i), in_val(c, "B", i)
                if sv == 0:
                    return av
                if sv == 1:
                    return bv
                return av if (av is not None and av == bv) else None
            return None  # $xor, $eq, $pmux, arithmetic, ...: unknown (conservative)

        return tv

    # tv(b) == 1 means b is 1 in scan mode whatever the functional inputs are.
    tv = make_tv(lambda b: 1 if (b in sm_bits or vnum(b) in sm_ids()) else None)

    used_waivers = set()
    gates_seen = set()

    def gate_name(cn):
        n = flat_name(cn)
        k = n.find(".$")  # drop yosys's anonymous cell suffix ($auto$proc_dlatch.cc:432:...)
        if k >= 0:
            n = n[:k]
        return n

    def waived(cn):
        n = gate_name(cn)
        hit = [w for w in a.waive_clock_gate if n == w or n.startswith(w + ".")]
        used_waivers.update(hit)
        return bool(hit)

    def gate_findings(cn):
        """Findings for one clock-gate latch: [] if scan mode forces it open (or it is waived)."""
        gates_seen.add(cn)
        if waived(cn):
            return []
        d = list(cells[cn]["connections"].get("D", []))
        name = gate_name(cn)
        if not any(isinstance(x, int) and depends_on_scan_mode(x) for x in d):
            return [f"clock gate {name}: latch (clock gate) has no scan-mode term in its D input"]
        if not all(tv(x) == 1 for x in d):
            return [
                f"clock gate {name}: scan mode does not force the gate open (its enable is not 1 when scan "
                f"mode = 1 whatever the functional enable is: test-enable floating, tied, inverted, gated by "
                f"a functional term, or the cell has no TE pin)"
            ]
        return []

    def trace(bit, kind):
        """Return list of violation strings for the cone feeding `bit`."""
        viol, seen, stack = [], set(), [(bit, False)]  # (bit, passed_scan_mux)
        while stack:
            b, passed = stack.pop()
            if (b, passed) in seen:
                continue
            seen.add((b, passed))
            if b in in_bits:
                if (
                    kind == "clock"
                    and not passed
                    and in_bits[b] != a.scan_mode
                    and in_bits[b] not in a.clock_port
                ):
                    viol.append(f"clock reaches port {in_bits[b]} without a scan-mode mux")
                continue
            if b not in drivers:
                continue
            cn, port = drivers[b]
            c = cells[cn]
            t = c["type"]
            if is_seq(t):
                if kind == "clock" and t.startswith("$dlatch"):
                    viol.extend(
                        gate_findings(cn)
                    )  # clean only if scan mode FORCES the latch D to 1
                else:
                    viol.append(f"{kind} is generated by sequential cell {cn} ({t})")
                continue
            if mux_is_scan(c):
                continue  # controlled: the scan branch is a port, the other branch is bypassed
            for _, x in cell_inputs(c):
                stack.append((x, passed))
        return viol

    violations = []
    n_async = n_seq = n_tap = 0

    def port_bits(name):
        if name not in ports:
            violations.append((name, "port", "PIN_SCAN", "port not found"))
            return set()
        return {b for b in ports[name]["bits"] if isinstance(b, int)}

    def under_any(cname, prefixes):
        n = flat_name(cname)
        return any(n.startswith(p + ".") for p in prefixes)

    pin_mux_bits = port_bits(a.tap_clock_mux_port) if a.tap_clock_mux_port else set()

    def mux_form(bit, leg0_ok, leg1_port):
        """`bit` is the output of a $mux with select = the pin, leg 0 accepted by leg0_ok, leg 1 = port leg1_port."""
        if bit not in drivers:
            return False
        c = cells[drivers[bit][0]]
        if c["type"] != "$mux" or not (set(c["connections"]["S"]) <= pin_mux_bits):
            return False
        i = c["connections"]["Y"].index(bit)
        a0, a1 = c["connections"]["A"][i], c["connections"]["B"][i]
        return (
            isinstance(a0, int)
            and isinstance(a1, int)
            and leg0_ok(a0)
            and cone_leaves(a1) == ({leg1_port}, set())
        )

    tap_cells = {cn for cn, c in cells.items() if is_seq(c["type"]) and in_tap(cn)}
    muxed_cells = set()  # cells that MUST have the pin-mux clock and reset form
    if a.tap_clock_mux_port:
        muxed_cells = {cn for cn in tap_cells if under_any(cn, a.tap_muxed_prefix)}
        for p_ in a.tap_muxed_prefix:
            if not any(under_any(cn, [p_]) for cn in muxed_cells):
                violations.append((p_, "prefix", "PIN_SCAN", "--tap-muxed-prefix matches no TAP cell (renamed?)"))
    elif a.tap_muxed_prefix or a.pin_quiet or a.pin_contained or a.pin_lockup:
        violations.append(("args", "cli", "PIN_SCAN", "the pin-scan rules need --tap-clock-mux-port"))

    # TAP boundary: the TCK domain may drive the rest of the SoC through the DECLARED nets only. This is the
    # compensating check for tools/cdc/cdc_config.yml, where `tck_i` is listed in reset_domains (cdc_snitch can then
    # no longer see a TCK-launched signal reaching a functional register). Any TAP-prefixed cell (flop or gate)
    # whose output bit feeds a non-TAP cell or an output port must be in the allowed net list.
    if a.tap_allowed_nets:
        allowed = set()
        for nn in a.tap_allowed_nets:
            if nn not in netnames:
                violations.append(
                    (nn, "net", "TAP_BOUNDARY", "allowed TAP output net not found (renamed?)")
                )
                continue
            allowed |= {b for b in netnames[nn]["bits"] if isinstance(b, int)}
        tap_any = {cn for cn in cells if in_tap(cn)}
        crossing = {}
        for cn, c in cells.items():
            if cn in tap_any:
                continue
            for _, b in cell_inputs(c):
                if b in drivers and drivers[b][0] in tap_any and b not in allowed:
                    crossing[b] = (drivers[b][0], cn)
        for pn, p in ports.items():
            if p["direction"] == "output":
                for b in p["bits"]:
                    if (
                        isinstance(b, int)
                        and b in drivers
                        and drivers[b][0] in tap_any
                        and b not in allowed
                    ):
                        crossing[b] = (drivers[b][0], f"port {pn}")
        for b, (src, dst) in sorted(crossing.items()):
            violations.append((src, "tap", "TAP_BOUNDARY", f"undeclared TAP output reaches {dst}"))
    # TAP reset synchroniser flops: async reset cone ends directly (and only) at the trst port.
    tap_sync = set()
    for cn in tap_cells:
        rb = [b for b in cells[cn]["connections"].get("ARST", []) if isinstance(b, int)]
        if rb and all(
            cone_leaves(b) == ({a.trst}, set())
            or (a.tap_clock_mux_port and mux_form(b, lambda x: cone_leaves(x) == ({a.trst}, set()), a.scan_rst))
            for b in rb
        ):
            tap_sync.add(cn)

    # Mixed-domain blocks (bead j41m.14/j41m.10, the MBIST control-word FIFO): TCK-clocked flops under --tck-prefix join
    # the TAP domain by CLOCK, not by name. They are deliberately left out of tap_any above, so the boundary list does
    # not have to name every internal net; the dedicated sink check below is what keeps them from leaking.
    tck_cells = set()
    if a.tck_prefix:
        def under(cname, prefixes):
            n = cname.replace("$flatten", "").replace("\\", "")
            return any(n.startswith(p + ".") for p in prefixes)

        for cn, c in cells.items():
            if is_seq(c["type"]) and cn not in tap_cells and under(cn, a.tck_prefix):
                ck = [b for b in (c["connections"].get("CLK") or c["connections"].get("EN") or [])
                      if isinstance(b, int)]
                if a.tap_clock_mux_port:
                    ok_ck = all(mux_form(b, lambda x: cone_leaves(x) == ({a.tck}, set()), a.scan_clk) for b in ck)
                else:
                    ok_ck = all(cone_leaves(b) == ({a.tck}, set()) for b in ck)
                if ck and ok_ck:
                    tck_cells.add(cn)
        tap_cells |= tck_cells
        if a.tap_clock_mux_port:
            muxed_cells |= tck_cells
        if len(tck_cells) < a.expect_tck_flops:
            violations.append(("tck", "block", "TCK_FLOPS",
                               f"expected at least {a.expect_tck_flops} TCK-domain flops under {a.tck_prefix}, "
                               f"found {len(tck_cells)} (prefix wrong or optimised away?)"))
        for sp in a.tck_sink:
            if not any(is_seq(c["type"]) and under(cn, [sp]) for cn, c in cells.items()):
                violations.append((sp, "prefix", "TCK_SINK", "declared sink prefix matches no sequential cell (renamed?)"))
        # Forward reachability from every TCK-domain flop through combinational cells to the sequential cells and
        # output ports it feeds (a backward cone per sink would be quadratic on a 20 k-flop netlist).
        fanout, out_bit_port = {}, {}
        for cn2, c2 in cells.items():
            for _, b in cell_inputs(c2):
                fanout.setdefault(b, []).append(cn2)
        for pn, p in ports.items():
            if p["direction"] == "output":
                for b in p["bits"]:
                    if isinstance(b, int):
                        out_bit_port[b] = pn
        reached = {}
        tck_mems = {cells[cn]["parameters"]["MEMID"] for cn in tck_cells if cells[cn]["type"].startswith("$memwr")}
        tck_reads = {cn for cn, c in cells.items()
                     if c["type"].startswith("$memrd") and c["parameters"]["MEMID"] in tck_mems}
        for tc in sorted(tck_cells | tck_reads):
            seen_c, stack = set(), [b for pn2, bs in cells[tc]["connections"].items()
                                    if cells[tc]["port_directions"].get(pn2) == "output"
                                    for b in bs if isinstance(b, int)]
            seen_b = set()
            while stack:
                b = stack.pop()
                if b in seen_b:
                    continue
                seen_b.add(b)
                if b in out_bit_port:
                    violations.append((out_bit_port[b], "port", "TCK_SINK", f"output port is driven by TCK-domain flop {tc}"))
                for cn2 in fanout.get(b, []):
                    if cn2 in seen_c:
                        continue
                    seen_c.add(cn2)
                    c2 = cells[cn2]
                    if is_seq(c2["type"]):
                        reached.setdefault(cn2, tc)
                    else:
                        stack.extend(x for pn2, bs in c2["connections"].items()
                                     if c2["port_directions"].get(pn2) == "output"
                                     for x in bs if isinstance(x, int))
        for cn2, tc in sorted(reached.items()):
            if cn2 not in tap_cells and cn2 not in tck_reads and not under(cn2, a.tck_sink):
                violations.append((cn2, cells[cn2]["type"], "TCK_SINK",
                                   f"reads TCK-domain flop {tc} without a declared synchroniser/holding register"))

    if a.scan_mode_net:
        # both legs of scan mode must exist: the 1a pin and the TAP
        legs_ports, legs_seqs = set(), set()
        for b in sm_bits:
            p_, s_ = cone_leaves(b)
            legs_ports |= p_
            legs_seqs |= s_
        if a.scan_mode not in legs_ports:
            violations.append(
                (
                    a.scan_mode_net,
                    "net",
                    "SCAN_MODE",
                    f"pin leg {a.scan_mode} missing from scan mode",
                )
            )
        if a.tap_prefix and not (legs_seqs & tap_cells):
            violations.append(
                (a.scan_mode_net, "net", "SCAN_MODE", "TAP leg missing from scan mode")
            )

    for cname, c in cells.items():
        t = c["type"]
        if not is_seq(t):
            continue
        n_seq += 1
        if cname in tap_cells:
            n_tap += 1
            ck = c["connections"].get("CLK") or c["connections"].get("EN") or []
            for b in ck:
                if cname in muxed_cells:
                    if not (isinstance(b, int) and mux_form(
                            b, lambda x: cone_leaves(x) == ({a.tck}, set()), a.scan_clk)):
                        violations.append((cname, t, "CLK", f"TCK-domain clock is not the {a.tap_clock_mux_port} "
                                           f"mux of {a.tck} and {a.scan_clk}"))
                elif isinstance(b, int) and cone_leaves(b) not in [
                    ({p_}, set()) for p_ in [a.tck, *a.tap_alt_clock]
                ]:
                    ph, sh = cone_leaves(b)
                    violations.append(
                        (
                            cname,
                            t,
                            "CLK",
                            f"TAP clock cone is not exactly port {a.tck} (or an alt clock {a.tap_alt_clock}): "
                            f"ports {sorted(ph)} seq {sorted(sh)[:3]}",
                        )
                    )
            for p in ASYNC_PORTS:
                for b in c["connections"].get(p, []):
                    if isinstance(b, int):
                        n_async += 1
                        ports_hit, seqs_hit = cone_leaves(b)

                        def trst_only(x):
                            px, sx = cone_leaves(x)
                            return px <= {a.trst} and sx <= tap_sync

                        if cname in muxed_cells:
                            if not mux_form(b, trst_only, a.scan_rst):
                                violations.append((cname, t, p, f"TCK-domain reset is not the "
                                                   f"{a.tap_clock_mux_port} mux of the TAP reset and {a.scan_rst}"))
                        elif not trst_only(b):
                            violations.append(
                                (
                                    cname,
                                    t,
                                    p,
                                    f"TAP reset cone not trst-only: ports "
                                    f"{sorted(ports_hit)} seq {sorted(seqs_hit - tap_sync)[:3]}",
                                )
                            )
            continue
        if t.startswith("$dlatch") and under_any(cname, a.pin_lockup):
            continue  # a lock-up latch has its own rule below
        # clock / latch enable
        ck = c["connections"].get("CLK") or c["connections"].get("EN") or []
        for b in ck:
            if isinstance(b, int):
                # a mux-selected clock counts as `passed`: handled by trace() stopping at the mux
                for v in trace(b, "clock"):
                    violations.append((cname, t, "CLK", v))
        for p in ASYNC_PORTS:
            for b in c["connections"].get(p, []):
                if isinstance(b, int):
                    n_async += 1
                    for v in trace(b, "reset"):
                        violations.append((cname, t, p, v))

    n_latch = 0
    for cname, c in cells.items():
        if c["type"].startswith("$dlatch") and cname not in tap_cells and not under_any(cname, a.pin_lockup):
            n_latch += 1
            if a.all_latches_need_scan_mode:
                for v in gate_findings(cname):
                    violations.append((cname, c["type"], "EN", v))

    for w in a.waive_clock_gate:
        if w not in used_waivers:
            violations.append(
                (w, "waiver", "CLOCK_GATE", f"waiver {w} matches no clock gate (stale or renamed?)")
            )

    n_rs_ok = 0
    if a.expect_reset_sync:
        n_rs_ok = check_reset_syncs(a, cells, ports, drivers, cell_inputs, cone_leaves, mux_form, violations)

    # ── Pin scan mode: nothing that scanned TCK-domain or holding flops can reach may move a control ──
    if pin_mux_bits and (a.pin_quiet or a.pin_contained or a.pin_lockup):
        pin_bits = port_bits(a.scan_mode)
        clk_bits = port_bits(a.scan_clk)
        tv_pin = make_tv(lambda b: 1 if b in pin_bits else None)

        def relevant(c, b):
            """Input bits that can move output bit `b` of combinational cell `c` with the pin at 1."""
            t, conn = c["type"], c["connections"]
            if t.startswith("$memrd"):
                return [x for x in conn.get("ADDR", []) if isinstance(x, int)]
            ybits = conn.get("Y", [])
            i = ybits.index(b) if b in ybits else None
            if i is not None and t == "$mux":
                sel = tv_pin(conn["S"][0])
                legs = {0: ["A"], 1: ["B"]}.get(sel, ["S", "A", "B"])
                out = [conn[p][0 if p == "S" else i] for p in legs]
            elif i is not None and t in ("$and", "$or", "$xor", "$not", "$pos", "$buf"):
                out = []
                for p in ("A", "B"):
                    bits = conn.get(p, [])
                    if i < len(bits):
                        out.append(bits[i])
                    elif bits:
                        out.append(bits[-1])  # sign extension (or a zero fill): over-approximate
            else:
                out = [x for _, x in cell_inputs(c)]
            return [x for x in out if isinstance(x, int)]

        def comb_read(c):
            return c["type"].startswith("$memrd") and int(str(c["parameters"].get("CLK_ENABLE", "0")), 2) == 0

        def make_dep(source_cells):
            memo = {}

            def dep(bit):
                """True if `bit` can depend on the state of a source cell while the pin is 1."""
                stack, visiting = [bit], set()
                while stack:
                    b = stack[-1]
                    if b in memo:
                        stack.pop()
                        continue
                    if tv_pin(b) is not None or b in in_bits or b not in drivers:
                        memo[b] = False
                        continue
                    cn = drivers[b][0]
                    c = cells[cn]
                    if cn in source_cells:
                        memo[b] = True
                        continue
                    if not c["type"].startswith("$") or (is_seq(c["type"]) and not comb_read(c)):
                        memo[b] = False
                        continue
                    ins = relevant(c, b)
                    pend = [x for x in ins if x not in memo]
                    if pend and b not in visiting:
                        visiting.add(b)
                        stack.extend(pend)
                        continue
                    memo[b] = any(memo.get(x, False) for x in ins)
                return memo[bit]

            return dep

        seqs = {cn for cn, c in cells.items() if is_seq(c["type"])}

        def seq_cone(bit):
            """Sequential cells in the pin-mode cone of `bit`."""
            seen, stack, hit = set(), [bit], set()
            while stack:
                b = stack.pop()
                if b in seen or tv_pin(b) is not None or b in in_bits or b not in drivers:
                    continue
                seen.add(b)
                cn = drivers[b][0]
                if cn in seqs or not cells[cn]["type"].startswith("$"):
                    hit.add(cn)
                    continue
                stack.extend(relevant(cells[cn], b))
            return hit

        n_quiet = 0
        for nn in a.pin_quiet:
            if nn not in netnames:
                violations.append((nn, "net", "PIN_QUIET", "net not found (renamed?)"))
                continue
            hit = set()
            for b in netnames[nn]["bits"]:
                if isinstance(b, int):
                    hit |= seq_cone(b)
            if hit:
                violations.append((nn, "net", "PIN_QUIET", f"moves with {len(hit)} sequential cell(s) while "
                                   f"{a.scan_mode} = 1, e.g. {gate_name(sorted(hit)[0])}"))
            n_quiet += 1

        n_lockup = 0
        lockups = {cn for cn in seqs if cells[cn]["type"].startswith("$dlatch") and under_any(cn, a.pin_lockup)}
        if a.pin_lockup:
            tv_func = make_tv(lambda b: 0 if b in pin_bits else None)
            tv_high = make_tv(lambda b: 1 if (b in pin_bits or b in clk_bits) else None)
            tv_low = make_tv(lambda b: 1 if b in pin_bits else (0 if b in clk_bits else None))
            for p_ in a.pin_lockup:
                if not any(under_any(cn, [p_]) for cn in lockups):
                    violations.append((p_, "prefix", "PIN_LOCKUP", "no latch under this prefix (removed or renamed?)"))
            for cn in sorted(lockups):
                c = cells[cn]
                pol = int(str(c["parameters"].get("EN_POLARITY", "1")), 2)
                en = c["connections"]["EN"][0]
                n_lockup += len(c["connections"]["Q"])
                ph, sh = cone_leaves(en) if isinstance(en, int) else (set(), set())
                if sh or not ph <= {a.tck, a.scan_clk, a.scan_mode}:
                    violations.append((cn, c["type"], "PIN_LOCKUP", f"latch enable cone is not the TCK mux and the "
                                       f"pin: ports {sorted(ph)} seq {sorted(sh)[:3]}"))
                    continue

                def open_(f):
                    v = f(en)
                    return None if v is None else int(v == pol)

                if open_(tv_func) != 1:
                    violations.append((cn, c["type"], "PIN_LOCKUP", "latch is not transparent in functional mode"))
                if open_(tv_high) != 0 or open_(tv_low) != 1:
                    violations.append((cn, c["type"], "PIN_LOCKUP", f"in pin scan mode the latch must be closed while "
                                       f"{a.scan_clk} is high and open while it is low: high {open_(tv_high)}, "
                                       f"low {open_(tv_low)}"))
        if n_lockup < a.expect_lockup_bits:
            violations.append(("lockup", "latch", "PIN_LOCKUP",
                               f"expected at least {a.expect_lockup_bits} lock-up latch bits, found {n_lockup}"))

        n_src = n_sinks = 0
        if a.pin_contained:
            sources = {cn for cn in seqs if under_any(cn, a.pin_contained)} | (tck_cells if a.tck_prefix else set())
            for p_ in a.pin_contained:
                if not any(under_any(cn, [p_]) for cn in sources):
                    violations.append((p_, "prefix", "PIN_CONTAINED", "prefix matches no sequential cell (renamed?)"))
            src_mems = {cells[cn]["parameters"]["MEMID"] for cn in sources if cells[cn]["type"].startswith("$memwr")}
            sources |= {cn for cn, c in cells.items()
                        if c["type"].startswith("$memrd") and c["parameters"]["MEMID"] in src_mems}
            n_src = len(sources)
            dep = make_dep(sources)
            allowed_ports = set(a.pin_contained_port)
            sinks = []  # (bit, where)
            for cn, c in cells.items():
                t = c["type"]
                if t == "$meminit" or (t.startswith("$") and not is_seq(t)):
                    continue
                data_pins = set()
                if t.startswith(("$memwr", "$memrd")):
                    data_pins = {"ADDR", "DATA", "EN", "SRST"}
                elif t.startswith(("$dff", "$adff", "$sdff", "$aldff")):
                    data_pins = {"D", "EN", "SRST"}
                elif cn in lockups:
                    data_pins = {"D"}
                if under_any(cn, a.pin_contained_sink):
                    data_pins = set()
                for pn, b in cell_inputs(c):
                    if pn not in data_pins:
                        sinks.append((b, f"{gate_name(cn)} pin {pn} ({t})"))
            for pn, p in ports.items():
                if p["direction"] == "output" and pn not in allowed_ports:
                    sinks.extend((b, f"output port {pn}") for b in p["bits"] if isinstance(b, int))
            n_sinks = len(sinks)
            bad = sorted({where for b, where in sinks if dep(b)})
            for where in bad:
                violations.append((where, "sink", "PIN_CONTAINED", f"a scanned TCK-domain or holding flop reaches it "
                                   f"while {a.scan_mode} = 1"))
        print(f"pin scan mode: {n_quiet} quiet net(s) checked; {n_src} source cell(s) against {n_sinks} sink bit(s); "
              f"{n_lockup} lock-up latch bit(s)")

    print(
        f"sequential cells: {n_seq}; async reset/set pins checked: {n_async}; scan-mode muxes: {gates}; "
        f"TAP-domain flops: {n_tap} (reset synchronisers: {len(tap_sync)}; "
        f"TCK-domain flops by clock: {len(tck_cells)})"
    )
    print(
        f"clock gates checked for the scan-mode force: {len(gates_seen)} "
        f"({len(used_waivers)} waiver(s) used): "
        + (", ".join(sorted({gate_name(g) for g in gates_seen})) or "none")
    )
    if a.expect_reset_sync:
        print(f"reset synchronisers verified: {n_rs_ok} of {len(a.expect_reset_sync)}")
    uniq = sorted(set(violations))
    print(f"violations: {len(uniq)}")
    for v in uniq[: a.max_print]:
        print("FAIL:", *v)
    if len(uniq) > a.max_print:
        print(f"... {len(uniq) - a.max_print} more")
    if n_tap < a.expect_tap_flops:
        print(
            f"FAIL: expected at least {a.expect_tap_flops} TAP-domain flops, found {n_tap} "
            f"(prefix wrong or optimised away?)"
        )
        return 1
    if len(gates_seen) < a.expect_clock_gates:
        print(
            f"FAIL: expected at least {a.expect_clock_gates} clock gates checked for the scan-mode force, "
            f"found {len(gates_seen)} (gates removed, renamed or no longer behind a traced flop?)"
        )
        return 1
    if n_latch < a.expect_latches_min:
        print(
            f"FAIL: expected at least {a.expect_latches_min} latches, found {n_latch} (clock gates removed or renamed?)"
        )
        return 1
    if n_seq < a.expect_seq_min:
        print(
            f"FAIL: expected at least {a.expect_seq_min} sequential cells, found {n_seq} (blackboxed or renamed?)"
        )
        return 1
    if a.max_async_pins is not None and n_async > a.max_async_pins:
        print(
            f"FAIL: expected at most {a.max_async_pins} async reset/set pins, found {n_async} "
            f"(a derived or async reset appeared in the block: it needs a scan-mode override)"
        )
        return 1
    if gates < a.expect_gates:
        print(
            f"FAIL: expected at least {a.expect_gates} scan-mode muxes, found {gates} (optimised away?)"
        )
        return 1
    return 1 if uniq else 0


if __name__ == "__main__":
    sys.exit(main())
