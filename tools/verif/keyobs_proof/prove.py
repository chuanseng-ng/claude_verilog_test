#!/usr/bin/env python3
"""Non-interference proof for the crypto_accel key observe compactor (Doc: tm:mod:crypto-key-
observe).

Flow per variant: sv2v (the front end of the physical design flow), then yosys flattens crypto_accel
to flops and word cells. A JSON pass CUTS every flop: Q becomes an input, D an output, with the scan
path added (every flop except key_q, rk_q and the three edge-detect flops loads a free value when
se = 1; se = free request & scan_wipe_done_o, the soc_top gate). A miter of two copies is then a
combinational problem.

The secret: pwdata of copy B may differ on any APB write to a KEY address, at any time, in any mode.

Proof (unbounded, one-step induction). Invariant:
  I1  every flop except key_q, rk_q, the AES state and DOUT0-3 is equal in both copies (obs_q
      included)
  I2  the edge detector reads all ones  ->  key_q, rk_q, AES state and DOUT0-3 are equal too
Base: both copies power up in the same arbitrary state, so I1 and I2 hold. Step: from ANY state with
I1 and I2, and any inputs, the next state has I1 and I2. I1 contains P1 (obs_q equal). Also proven:
  P2  no open gate and no shift  ->  the next obs_q is 0
  P3  scan_mode_i = 1 and wipe done  ->  every scannable flop and every output is equal
Negative controls unroll the same transition from a shared arbitrary state that starts in reset and
functional mode, and must find a trace with a different obs_q. The nc_induct_* controls run on the
induction miter itself, so a harness that proves nothing (contradictory assumptions, say) fails.

usage: prove.py [--work DIR] [--only NAME[,NAME...]] [--engine sat|smt] [--jobs N]
  smt (default) = yosys-smtbmc with bitwuzla; sat = yosys built-in MiniSAT (independent second
      solver, slow).
Tools: env YOSYS, SV2V, SMT_BIN (directory with bitwuzla).
"""

import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
NIX = "/nix/store/"
YOSYS = os.environ.get(
    "YOSYS", NIX + "4bmfi4470w0i3ixcaidfki18d3fyqvva-yosys-with-plugins-0.62/bin/yosys"
)
SV2V = os.environ.get("SV2V", NIX + "bknj130bjxz018c73yawkjmbzjhppqbc-sv2v-0.0.13.1/bin/sv2v")
SMT_BIN = os.environ.get(
    "SMT_BIN", NIX + "zrcmy1ak6dzhjc48nw3iyi49y34zkj3f-bitwuzla-unstable-2022-10-03/bin"
)
SOURCES = [
    "rtl/soc/apb4_register_bank.sv",
    "rtl/periph/aes128_core.sv",
    "rtl/periph/sha256_core.sv",
    "rtl/periph/crypto_accel.sv",
]
CA, AES = SOURCES[3], SOURCES[1]
NONSCAN = re.compile(r"(^|\.)(key_q|rk_q|scan_s1_q|scan_s2_q|scan_prev_q)(\[\d+\])?$")

GATE = "assign obs_en_w = scan_mode_i & scan_s1_q & scan_s2_q & scan_prev_q;"
SEL = "assign key_bus_sel_w = ~(scan_mode_i | scan_s1_q | scan_s2_q | scan_prev_q);"
Q_TAP = [
    (
        CA,
        "key_tap_w[      (j + 32 -  4) % 32] ^ key_tap_w[32 + (j + 32 - 13) % 32]",
        "key_q[          (j + 32 -  4) % 32] ^ key_q[    32 + (j + 32 - 13) % 32]",
    ),
    (
        CA,
        "key_tap_w[64 + (j + 32 - 22) % 32] ^ key_tap_w[96 + (j + 32 - 31) % 32]",
        "key_q[    64 + (j + 32 - 22) % 32] ^ key_q[    96 + (j + 32 - 31) % 32]",
    ),
]
CLASSES = ("ctl", "sec", "key", "rk", "sync", "obs")
SECRET = ("key", "rk", "sec")
BMC_STEPS = 12
KEY_CLR = "if (!rst_n || wipe_w) key_d = 128'h0;"

OLD_WIPE_GATE = (
    "assign obs_en_w = ~((scan_mode_i ^ scan_prev_q) | (scan_s1_q ^ scan_prev_q) | wipe_w);"
)

# Every reader of scan_mode_i gets its OWN free value per bit (a change of the pin at a clock edge,
# seen differently by different gates): g_i[127:0] key mask, [255:128] round-key mask, [287:256]
# observe gate, [319:288] write-data select. With "meta" the synchroniser sample is free as well.
GLITCH = [
    (
        CA,
        "    input  logic scan_mode_i,\n",
        "    input  logic scan_mode_i,\n    input  logic [319:0] g_i,\n",
    ),
    (
        CA,
        "assign key_eff_w = key_q & {128{~scan_mode_i}};",
        "assign key_eff_w = key_q & ~g_i[127:0];",
    ),
    (CA, ".scan_mode_i(scan_mode_i),", ".scan_mode_i(g_i[255:128]),"),
    (AES, "    input  logic         scan_mode_i,", "    input  logic [127:0] scan_mode_i,"),
    (
        AES,
        "assign rk_eff_w  = rk_q & {128{~scan_mode_i}};",
        "assign rk_eff_w  = rk_q & ~scan_mode_i;",
    ),
    (
        CA,
        "obs_q[j] <= obs_en_w & (",
        "obs_q[j] <= (g_i[256 + j] & scan_s1_q & scan_s2_q & scan_prev_q) & (",
    ),
    (
        CA,
        "(pwdata & {32{key_bus_sel_w}}) | (msg_q[31:0] & {32{~key_bus_sel_w}});",
        "(pwdata & ~(g_i[319:288] | {32{scan_s1_q | scan_s2_q | scan_prev_q}}))"
        "\n                         | (msg_q[31:0]\n"
        "                            & (g_i[319:288]"
        " | {32{scan_s1_q | scan_s2_q | scan_prev_q}}));",
    ),
]

# name -> (SBOX_PARALLEL, edits, options, expected verdict)
#   options: meta = the first synchroniser flop samples a free value; same_bus = pwdata may differ
#   only while scan_mode_i = 0; glitch = the inputs g_i of GLITCH are free and so is the shift
#   enable.
VARIANTS = {
    "proof_sbox16": (16, [], (), "PASS"),
    "proof_sbox4": (4, [], (), "PASS"),
    "proof_sync_meta": (16, [], ("meta",), "PASS"),
    # Also: the shift enable is free (not gated by wipe done), so P3 does not apply.
    "proof_mode_glitch": (16, GLITCH, ("meta", "glitch"), "PASS"),
    # Control for the variant above: a write-data select without the edge-detector flops must leak.
    "nc_mode_glitch_select": (
        16,
        GLITCH[:-1]
        + [
            (
                CA,
                "(pwdata & {32{key_bus_sel_w}}) | (msg_q[31:0] & {32{~key_bus_sel_w}});",
                "(pwdata & ~g_i[319:288]) | (msg_q[31:0] & g_i[319:288]);",
            )
        ],
        ("glitch",),
        "FAIL",
    ),
    "nc_no_wipe_gate": (16, [(CA, GATE, "assign obs_en_w = scan_mode_i;")], (), "FAIL"),
    # The wipe condition alone ("mode and detector flops agree"): it also opens in functional mode.
    "nc_no_scan_gate": (16, [(CA, GATE, OLD_WIPE_GATE)], (), "FAIL"),
    "nc_no_gate_at_all": (16, [(CA, GATE, "assign obs_en_w = 1'b1;")], (), "FAIL"),
    "nc_q_tap_gated": (16, Q_TAP, (), "PASS"),
    "nc_q_tap_no_wipe_gate": (
        16,
        Q_TAP + [(CA, GATE, "assign obs_en_w = scan_mode_i;")],
        (),
        "FAIL",
    ),
    "nc_key_byte_not_wiped": (
        16,
        [
            (
                CA,
                KEY_CLR,
                "if (!rst_n) key_d = 128'h0; else if (wipe_w) key_d = {120'h0, key_q[7:0]};",
            )
        ],
        (),
        "FAIL",
    ),
    "nc_bus_data_in_scan_mode": (16, [(CA, SEL, "assign key_bus_sel_w = 1'b1;")], (), "FAIL"),
    "nc_bus_data_but_same_bus_in_scan": (
        16,
        [(CA, SEL, "assign key_bus_sel_w = 1'b1;")],
        ("same_bus",),
        "PASS",
    ),
    # Controls on the induction miter. Each keeps one assertion, which must fail. "vacuity" asserts
    # false: it fails only if the assumptions of the step can be satisfied.
    "nc_induct_vacuity": (16, [], ("induct:vacuity",), "FAIL"),
    "nc_induct_no_gate": (
        16,
        [(CA, GATE, "assign obs_en_w = 1'b1;")],
        ("induct:p1_obs",),
        "FAIL",
    ),
    "nc_induct_bus_data": (
        16,
        [(CA, SEL, "assign key_bus_sel_w = 1'b1;")],
        ("induct:p1_obs",),
        "FAIL",
    ),
    "nc_induct_byte_not_wiped": (
        16,
        [
            (
                CA,
                KEY_CLR,
                "if (!rst_n) key_d = 128'h0; else if (wipe_w) key_d = {120'h0, key_q[7:0]};",
            )
        ],
        ("induct:i2_clean",),
        "FAIL",
    ),
}


def induct_target(opts: tuple[str, ...]) -> str | None:
    """The single assertion of a control on the induction miter, else None."""
    return next((o.split(":", 1)[1] for o in opts if o.startswith("induct:")), None)


def is_secret_data(net: str) -> bool:
    """Scanned flops that hold key-derived data in functional mode: the AES state and DOUT0-3.

    A wrong name here cannot hide a leak of obs_q: a flop left in the public class gets a STRONGER
    invariant.
    """
    if re.search(r"(^|\.)s_q(\[|$)", net):
        return True
    m = re.fullmatch(r"regs_o\[(\d+)\]", net)
    return bool(m) and 14 * 32 <= int(m.group(1)) < 18 * 32


def run(cmd: list[str], log: Path, cwd: Path) -> int:
    with log.open("w") as f:
        return subprocess.run(
            cmd,
            cwd=cwd,
            stdout=f,
            stderr=subprocess.STDOUT,
            check=False,
            env={**os.environ, "PATH": f"{SMT_BIN}:{Path(YOSYS).parent}:{os.environ['PATH']}"},
        ).returncode


def cut(js: dict, meta: bool) -> dict[str, list[str]]:
    """Remove every flop: Q becomes an input s_<class>, D (behind the scan mux) output n_<class>."""
    (mod,) = [m for m in js["modules"].values() if m.get("cells")]
    names: dict[int, list[str]] = {}
    for net, info in mod["netnames"].items():
        for i, bit in enumerate(info["bits"]):
            names.setdefault(bit, []).append(f"{net}[{i}]" if len(info["bits"]) > 1 else net)
    top_bit = max(b for n in mod["netnames"].values() for b in n["bits"] if isinstance(b, int))

    def fresh(n: int) -> list[int]:
        nonlocal top_bit
        top_bit += n
        return list(range(top_bit - n + 1, top_bit + 1))

    state: dict[str, list] = {k: [] for k in CLASSES}
    nxt: dict[str, list] = {k: [] for k in CLASSES}
    labels: dict[str, list[str]] = {k: [] for k in CLASSES}
    se, meta_bit = fresh(1), fresh(1)
    si: list[int] = []
    new_cells = {}
    for cname, cell in list(mod["cells"].items()):
        typ = cell["type"]
        if typ != "$dff":
            assert not re.match(r"\$(.*ff|.*latch|mem)", typ), f"unexpected state cell {typ}"
            continue
        conn = cell["connections"]
        d = list(conn["D"])
        scanned = []
        for i, q in enumerate(conn["Q"]):
            ns = names.get(q, [])
            public = [n for n in ns if not n.startswith("$")] or ns
            hit = next((m for m in (NONSCAN.search(n) for n in ns) if m), None)
            if hit:
                base = hit.group(2)
                cls = {"key_q": "key", "rk_q": "rk"}.get(base, "sync")
                if meta and base == "scan_s1_q":
                    d[i] = meta_bit[0]
            else:
                scanned.append(i)
                if any(re.search(r"(^|\.)obs_q(\[|$)", n) for n in ns):
                    cls = "obs"
                elif any(is_secret_data(n) for n in ns):
                    cls = "sec"
                else:
                    cls = "ctl"
            state[cls].append((q, cname, i))
            labels[cls].append(public[0])
        if scanned:
            s_bits = fresh(len(scanned))
            y = fresh(len(scanned))
            si += s_bits
            new_cells[f"$scanmux${cname}"] = {
                "hide_name": 1,
                "type": "$mux",
                "parameters": {"WIDTH": format(len(y), "032b")},
                "attributes": {},
                "port_directions": {"A": "input", "B": "input", "S": "input", "Y": "output"},
                "connections": {"A": [d[i] for i in scanned], "B": s_bits, "S": se, "Y": y},
            }
            for k, i in enumerate(scanned):
                d[i] = y[k]
        conn["D"] = d
    for cls, entries in state.items():
        nxt[cls] = [mod["cells"][c]["connections"]["D"][i] for _, c, i in entries]
    for cname in {c for entries in state.values() for _, c, _ in entries}:
        del mod["cells"][cname]
    mod["cells"].update(new_cells)
    ports = [("se", se, "input"), ("si", si, "input"), ("meta_i", meta_bit, "input")]
    ports += [(f"s_{k}", [q for q, _, _ in v], "input") for k, v in state.items()]
    ports += [(f"n_{k}", v, "output") for k, v in nxt.items()]
    for pname, bits, direction in ports:
        mod["ports"][pname] = {"direction": direction, "bits": bits}
        mod["netnames"][pname] = {"bits": bits}
    mod["attributes"].pop("top", None)
    js["modules"] = {"dut": mod}
    return labels


def miter(w: dict[str, int], opts: tuple[str, ...], steps: int) -> str:
    """Two copies of the cut design. steps = 0: the induction step; else a bounded unrolling."""
    induct = steps == 0
    k = 1 if induct else steps
    ports, body = [], []

    def inp(name: str, width: int) -> str:
        ports.append(f"input wire [{width - 1}:0] {name}")
        return name

    if induct:
        for cls in CLASSES:
            inp(f"s0_{cls}", w[cls])
        for cls in SECRET:
            inp(f"b0_{cls}", w[cls])
            body.append(f"always @* if (&s0_sync) assume (b0_{cls} == s0_{cls});")
    else:
        for cls in CLASSES:
            inp(f"s0_{cls}", w[cls])
    for t in range(k):
        rst, mode, req = inp(f"rst_n{t}", 1), inp(f"scan_mode{t}", 1), inp(f"scan_en{t}", 1)
        psel, pen, pwr = inp(f"psel{t}", 1), inp(f"penable{t}", 1), inp(f"pwrite{t}", 1)
        paddr, pstrb = inp(f"paddr{t}", 12), inp(f"pstrb{t}", 4)
        pwd, sec, si, mt = (
            inp(f"pwdata{t}", 32),
            inp(f"secret{t}", 32),
            inp(f"si{t}", w["si"]),
            inp(f"meta{t}", 1),
        )
        keywr = f"(psel{t} && pwrite{t} && paddr{t}[11:2] >= 10'd2 && paddr{t}[11:2] <= 10'd5)"
        differ = f"({keywr} && !scan_mode{t})" if "same_bus" in opts else keywr
        body.append(f"wire [31:0] pwdata_b{t} = {differ} ? {sec} : {pwd};")
        if "glitch" in opts:
            inp(f"g{t}", 320)
            body.append(f"wire se{t} = {req};")
        else:
            body.append(f"wire se{t} = {req} & wd_a{t};")
        for c in "ab":
            conn = [
                ".clk(1'b0)",
                f".rst_n({rst})",
                f".scan_mode_i({mode})",
                f".psel({psel})",
                f".penable({pen})",
                f".pwrite({pwr})",
                f".paddr({paddr})",
                f".pstrb({pstrb})",
                f".pwdata({pwd if c == 'a' else f'pwdata_b{t}'})",
                f".se(se{t})",
                f".si({si})",
                f".meta_i({mt})",
            ]
            for o, width in (("wd", 1), ("prdata", 32), ("pready", 1), ("pslverr", 1), ("irq", 1)):
                body.append(f"wire [{width - 1}:0] {o}_{c}{t};")
            conn += [
                f".scan_wipe_done_o(wd_{c}{t})",
                f".prdata(prdata_{c}{t})",
                f".pready(pready_{c}{t})",
                f".pslverr(pslverr_{c}{t})",
                f".irq_o(irq_{c}{t})",
            ]
            for cls in CLASSES:
                if t == 0:
                    src = f"b0_{cls}" if induct and c == "b" and cls in SECRET else f"s0_{cls}"
                else:
                    src = f"n_{cls}_{c}{t - 1}"
                body.append(f"wire [{w[cls] - 1}:0] n_{cls}_{c}{t};")
                conn += [f".s_{cls}({src})", f".n_{cls}(n_{cls}_{c}{t})"]
            if "glitch" in opts:
                conn.append(f".g_i(g{t})")
            body.append(f"dut u_{c}{t} ({', '.join(conn)});")
        outs = " && ".join(
            f"{o}_a{t} == {o}_b{t}" for o in ("wd", "prdata", "pready", "pslverr", "irq")
        )
        obs_now = "s0_obs == s0_obs" if t == 0 else f"n_obs_a{t - 1} == n_obs_b{t - 1}"
        if induct:
            eq = " && ".join(f"n_{c}_a0 == n_{c}_b0" for c in CLASSES if c not in SECRET)
            eqs = " && ".join(f"n_{c}_a0 == n_{c}_b0" for c in SECRET)
            body += [
                "always @* begin",
                f"  i1_public: assert ({eq});",
                "  p1_obs: assert (n_obs_a0 == n_obs_b0);",
                f"  i2_clean: assert (!(&n_sync_a0) || ({eqs}));",
            ]
            if "glitch" not in opts:
                wiped = "scan_mode0 && wd_a0"
                body += [
                    f"  p2_zero: assert (({wiped}) || se0 || n_obs_a0 == 0);",
                    f"  p3_scan: assert (!({wiped}) || (s0_sec == b0_sec && {outs}));",
                ]
            body.append("end")
            target = induct_target(opts)
            if target:
                first = body.index("always @* begin")
                asserts = [ln for ln in body[first:] if ln.startswith(f"  {target}:")]
                if target == "vacuity":
                    asserts = ["  vacuity: assert (1'b0);"]
                assert len(asserts) == 1, f"no single assertion {target}"
                body[first:] = ["always @* begin", *asserts, "end"]
        else:
            body.append(f"always @* p1_obs{t}: assert ({obs_now});")
            if t == 0:
                body.append("always @* assume (!rst_n0);")
            if t < 4:
                body.append(f"always @* assume (!scan_mode{t});")
    return (
        "module miter (\n  "
        + ",\n  ".join(ports)
        + "\n);\n  "
        + "\n  ".join(body)
        + "\nendmodule\n"
    )


def variant(name: str, work: Path, engine: str) -> tuple[str, str, str]:
    sbox, edits, opts, expect = VARIANTS[name]
    out = work / name
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    srcs = []
    for rel in SOURCES:
        text = (ROOT / rel).read_text()
        for f, old, new in edits:
            if f == rel:
                assert text.count(old) == 1, f"{name}: pattern not unique in {rel}: {old}"
                text = text.replace(old, new)
        (out / Path(rel).name).write_text(text)
        srcs.append(Path(rel).name)
    (out / "front.ys").write_text(
        f"read_verilog -sv dut.v\nchparam -set SBOX_PARALLEL {sbox} crypto_accel\n"
        "hierarchy -top crypto_accel\n"
        "setattr -mod -unset keep_hierarchy\nproc -norom\nflatten\nchformal -remove\n"
        "memory -nordff\n"
        "opt -keepdc\ndffunmap\nopt_clean -purge\nwrite_json flat.json\n"
    )
    if run([SV2V, "-w", "dut.v", *srcs], out / "sv2v.log", out) or run(
        [YOSYS, "-q", "-s", "front.ys"], out / "front.log", out
    ):
        return name, "ERROR", "front end, see sv2v.log / front.log"
    js = json.loads((out / "flat.json").read_text())
    labels = cut(js, "meta" in opts)
    w = {k: len(v) for k, v in labels.items()}
    w["si"] = w["ctl"] + w["sec"] + w["obs"]
    (out / "cut.json").write_text(json.dumps(js))
    (out / "flops.json").write_text(json.dumps(labels, indent=1))
    target = induct_target(opts)
    induct = expect == "PASS" or target is not None
    steps = 0 if induct else BMC_STEPS
    (out / "miter.sv").write_text(miter(w, opts, steps))
    build = (
        "read_json cut.json\nread_verilog -sv -formal miter.sv\nhierarchy -top miter\n"
        "proc\nflatten\n"
        "opt_expr -keepdc\nopt_merge\nopt_clean\n"
    )
    if engine == "sat":
        (out / "solve.ys").write_text(
            build + "async2sync\nchformal -lower\nsat -prove-asserts -set-assumes\n"
        )
        run([YOSYS, "-s", "solve.ys"], out / "solve.log", out)
        log = (out / "solve.log").read_text()
        got = "PASS" if "SUCCESS!" in log else "FAIL" if "FAIL!" in log else "ERROR"
        if induct and "Imported 0 cells to SAT database" in log:
            got = "ERROR"
    else:
        (out / "solve.ys").write_text(
            build + "async2sync\nchformal -lower\nwrite_smt2 -wires miter.smt2\n"
        )
        run([YOSYS, "-q", "-s", "solve.ys"], out / "smt2.log", out)
        rc = run(
            [str(Path(YOSYS).parent / "yosys-smtbmc"), "-s", "bitwuzla", "-t", "1", "miter.smt2"],
            out / "solve.log",
            out,
        )
        log = (out / "solve.log").read_text()
        got = (
            "PASS"
            if rc == 0 and "Status: PASSED" in log
            else "FAIL"
            if "Status: FAILED" in log
            else "ERROR"
        )
    counts = " ".join(f"{k}={len(v)}" for k, v in labels.items())
    failed = sorted(set(re.findall(r"Assert failed in miter: (\S+)", log)))
    if target and got == "FAIL" and failed != [target]:
        got = "ERROR"
    how = "induction" if induct else f"unrolled {steps} steps"
    return (
        name,
        got,
        f"expected {expect}; {how}; flops {counts}" + (f"; {failed}" if failed else ""),
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", type=Path, default=Path("keyobs_proof_work"))
    ap.add_argument("--only")
    ap.add_argument("--engine", choices=("sat", "smt"), default="smt")
    ap.add_argument("--jobs", type=int, default=1)
    a = ap.parse_args()
    names = a.only.split(",") if a.only else list(VARIANTS)
    bad = []
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as pool:
        for name, got, info in pool.map(lambda n: variant(n, a.work.resolve(), a.engine), names):
            print(f"{name:34s} {got:6s} {info}", flush=True)
            if got != VARIANTS[name][3]:
                bad.append(name)
    print(f"{len(names) - len(bad)}/{len(names)} variants as expected; unexpected: {bad or 'none'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
