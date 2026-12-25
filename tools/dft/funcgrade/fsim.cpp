// Bit-parallel three-valued sequential fault simulator for the model that model.py writes.
//
// Lane 0 of every batch is the good machine; each other lane carries one stuck-at fault. A signal is the pair
// (c0, c1): "can be 0", "can be 1"; both set is X. Flops, latches and SRAM words start as X. Zero delay: all flops
// whose clock edges settle in the same round sample before any of them changes. A fault is detected at a strobe
// only when the good output is known and the faulty output is known and different.
//
// usage: fsim MODEL_DIR/model.txt STIM FAULT_IDS OUT [jobs]
#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <cstdint>
#include <ctime>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

typedef uint64_t W __attribute__((vector_size(32)));
struct V {
    W c0, c1;
};
static const W ZERO = {0, 0, 0, 0};
static const W ALL = {~0ull, ~0ull, ~0ull, ~0ull};
static const int LANES = 256;
#include "cells.h"

static inline bool any(W w) { return (w[0] | w[1] | w[2] | w[3]) != 0; }
static inline bool same(const V &a, const V &b) { return !any((a.c0 ^ b.c0) | (a.c1 ^ b.c1)); }
static inline W bit(int lane) {
    W w = ZERO;
    w[lane / 64] = 1ull << (lane % 64);
    return w;
}
static inline int get(W w, int lane) { return (w[lane / 64] >> (lane % 64)) & 1; }
static inline V mux(W sel, const V &a, const V &b) {
    return {(a.c0 & sel) | (b.c0 & ~sel), (a.c1 & sel) | (b.c1 & ~sel)};
}
static inline V join(W sel, const V &a, const V &b) { return {a.c0 | (b.c0 & sel), a.c1 | (b.c1 & sel)}; }
static const V VX = {ALL, ALL};

enum Kind { COMB, FORCE, LATCH };
struct Gate {
    int kind, type, out, n, in[6], aux, rank;
};
struct Flop {
    int q, d, clk, clr, pre;
};
struct Port1 {
    int depth, width, abits;
    int clk0, csb0, web0, wmask[4], clk1, csb1;
    std::vector<int> addr0, din0, dout0, addr1, dout1;
};
struct RamState {
    V pclk0, pclk1, csb0, web0, wmask[4], csb1;
    std::vector<V> addr0, din0, addr1, mem;
    W dead;  // lanes whose whole memory is unknown
};

static long n_eval, n_flop, n_round;
static std::vector<Gate> gates;
static std::vector<Flop> flops;
static std::vector<Port1> rams;
static std::vector<std::pair<int, int>> fault_site;  // fault id -> (gate, stuck)
static std::vector<std::pair<std::string, int>> ins, outs;
static int nnets, net0, net1, maxrank;

struct Fan {
    std::vector<int> start, list;
    void build(int n, const std::vector<std::pair<int, int>> &edges) {
        start.assign(n + 1, 0);
        for (auto &e : edges) start[e.first + 1]++;
        for (int i = 0; i < n; i++) start[i + 1] += start[i];
        list.resize(edges.size());
        std::vector<int> fill(start.begin(), start.end() - 1);
        for (auto &e : edges) list[fill[e.first]++] = e.second;
    }
};
static Fan fan_gate, fan_clk, fan_d, fan_ram;

static void die(const char *msg) {
    fprintf(stderr, "fsim: %s\n", msg);
    exit(2);
}

// A gate that copies its input (every unfaulted buffer, clock buffers above all) becomes a net alias.
static void collapse_buffers() {
    std::vector<int> parent(nnets);
    for (int i = 0; i < nnets; i++) parent[i] = i;
    auto root = [&](int n) {
        while (parent[n] != n) n = parent[n] = parent[parent[n]];
        return n;
    };
    static const V probe[3] = {{ALL, ZERO}, {ZERO, ALL}, {ALL, ALL}};
    std::vector<Gate> kept;
    std::vector<int> moved(gates.size(), -1);
    for (size_t i = 0; i < gates.size(); i++) {
        const Gate &g = gates[i];
        bool copy = g.kind == COMB && g.n == 1;
        for (int k = 0; copy && k < 3; k++) {
            int in = 0;
            V o;
            cell_eval(g.type, &probe[k], &in, o);
            copy = same(o, probe[k]);
        }
        if (copy) {
            parent[root(g.out)] = root(g.in[0]);
        } else {
            moved[i] = kept.size();
            kept.push_back(g);
        }
    }
    gates.swap(kept);
    for (auto &f : fault_site)
        if (f.first >= 0) f.first = moved[f.first];
    auto fix = [&](int &n) {
        if (n >= 0) n = root(n);
    };
    for (Gate &g : gates) {
        fix(g.out);
        for (int k = 0; k < g.n; k++) fix(g.in[k]);
    }
    for (Flop &x : flops) fix(x.q), fix(x.d), fix(x.clk), fix(x.clr), fix(x.pre);
    for (Port1 &r : rams) {
        fix(r.clk0), fix(r.csb0), fix(r.web0), fix(r.clk1), fix(r.csb1);
        for (int &n : r.wmask) fix(n);
        for (auto *v : {&r.addr0, &r.din0, &r.dout0, &r.addr1, &r.dout1})
            for (int &n : *v) fix(n);
    }
    for (auto &p : ins) fix(p.second);
    for (auto &p : outs) fix(p.second);
}

static void load(const char *path) {
    std::ifstream f(path);
    if (!f) die("cannot open model");
    std::string tag;
    int nlatch = 0;
    while (f >> tag) {
        if (tag == "n") {
            f >> nnets >> net0 >> net1;
        } else if (tag == "g") {
            Gate g{};
            g.kind = COMB;
            f >> g.type >> g.out >> g.n;
            for (int i = 0; i < g.n; i++) f >> g.in[i];
            gates.push_back(g);
        } else if (tag == "x") {
            int k, stuck;
            Gate g{};
            g.kind = FORCE;
            g.n = 1;
            f >> k >> g.out >> g.in[0] >> stuck;
            if ((int)fault_site.size() <= k) fault_site.resize(k + 1, {-1, 0});
            fault_site[k] = {(int)gates.size(), stuck};
            gates.push_back(g);
        } else if (tag == "l") {
            Gate g{};
            g.kind = LATCH;
            g.n = 2;
            f >> g.out >> g.in[0] >> g.in[1];
            g.aux = nlatch++;
            gates.push_back(g);
        } else if (tag == "f") {
            Flop x;
            f >> x.q >> x.d >> x.clk >> x.clr >> x.pre;
            flops.push_back(x);
        } else if (tag == "s") {
            Port1 r;
            f >> r.depth >> r.width >> r.abits >> r.clk0 >> r.csb0 >> r.web0;
            for (int i = 0; i < 4; i++) f >> r.wmask[i];
            auto bus = [&](std::vector<int> &v, int n) {
                v.resize(n);
                for (int &x : v) f >> x;
            };
            bus(r.addr0, r.abits);
            bus(r.din0, r.width);
            bus(r.dout0, r.width);
            f >> r.clk1 >> r.csb1;
            bus(r.addr1, r.abits);
            bus(r.dout1, r.width);
            rams.push_back(r);
        } else {
            std::string name;
            int net;
            f >> name >> net;
            (tag == "i" ? ins : outs).push_back({name, net});
        }
    }
    collapse_buffers();
    std::vector<int> driver(nnets, -1), indeg(gates.size(), 0), order;
    std::vector<std::pair<int, int>> eg, ec, ed, er;
    for (size_t i = 0; i < gates.size(); i++) driver[gates[i].out] = i;
    for (size_t i = 0; i < gates.size(); i++)
        for (int k = 0; k < gates[i].n; k++) {
            eg.push_back({gates[i].in[k], (int)i});
            if (driver[gates[i].in[k]] >= 0) indeg[i]++;
        }
    fan_gate.build(nnets, eg);
    for (size_t i = 0; i < gates.size(); i++)
        if (!indeg[i]) order.push_back(i);
    for (size_t h = 0; h < order.size(); h++) {
        Gate &g = gates[order[h]];
        for (int e = fan_gate.start[g.out]; e < fan_gate.start[g.out + 1]; e++) {
            int d = fan_gate.list[e];
            gates[d].rank = std::max(gates[d].rank, g.rank + 1);
            if (!--indeg[d]) order.push_back(d);
        }
        maxrank = std::max(maxrank, g.rank);
    }
    if (order.size() != gates.size()) {
        fprintf(stderr, "fsim: %zu gates on combinational loops\n", gates.size() - order.size());
        exit(2);
    }
    for (size_t i = 0; i < flops.size(); i++) {
        ec.push_back({flops[i].clk, (int)i});
        if (flops[i].clr >= 0) ec.push_back({flops[i].clr, (int)i});
        if (flops[i].pre >= 0) ec.push_back({flops[i].pre, (int)i});
        ed.push_back({flops[i].d, (int)i});
    }
    for (size_t i = 0; i < rams.size(); i++) {
        er.push_back({rams[i].clk0, (int)i});
        er.push_back({rams[i].clk1, (int)i});
    }
    fan_clk.build(nnets, ec);
    fan_d.build(nnets, ed);
    fan_ram.build(nnets, er);
}

struct Sim {
    std::vector<V> val, latch, pclk, nextq;
    std::vector<W> f0, f1;
    std::vector<RamState> ram;
    std::vector<std::vector<int>> queue;
    std::vector<char> inq, fdirty, xclk, rdirty;
    std::vector<int> dirty, rlist;

    Sim()
        : val(nnets, VX), pclk(flops.size(), VX), nextq(flops.size()), f0(gates.size(), ZERO), f1(gates.size(), ZERO),
          ram(rams.size()), queue(maxrank + 1), inq(gates.size(), 0), fdirty(flops.size(), 0),
          xclk(flops.size(), 0), rdirty(rams.size(), 0) {
        int nlatch = 0;
        for (auto &g : gates) nlatch += g.kind == LATCH;
        latch.assign(nlatch, VX);
        for (size_t i = 0; i < rams.size(); i++) {
            RamState &s = ram[i];
            s.pclk0 = s.pclk1 = s.csb0 = s.web0 = s.csb1 = VX;
            s.dead = ALL;
            for (int k = 0; k < 4; k++) s.wmask[k] = VX;
            s.addr0.assign(rams[i].abits, VX);
            s.addr1.assign(rams[i].abits, VX);
            s.din0.assign(rams[i].width, VX);
            s.mem.assign((size_t)rams[i].depth * rams[i].width, VX);
        }
    }

    void set(int net, const V &v) {
        if (same(val[net], v)) return;
        val[net] = v;
        for (int e = fan_gate.start[net]; e < fan_gate.start[net + 1]; e++) {
            int g = fan_gate.list[e];
            if (!inq[g]) inq[g] = 1, queue[gates[g].rank].push_back(g);
        }
        for (int e = fan_clk.start[net]; e < fan_clk.start[net + 1]; e++) mark(fan_clk.list[e]);
        for (int e = fan_d.start[net]; e < fan_d.start[net + 1]; e++)
            if (xclk[fan_d.list[e]]) mark(fan_d.list[e]);
        for (int e = fan_ram.start[net]; e < fan_ram.start[net + 1]; e++) {
            int r = fan_ram.list[e];
            if (!rdirty[r]) rdirty[r] = 1, rlist.push_back(r);
        }
    }
    void mark(int f) {
        if (!fdirty[f]) fdirty[f] = 1, dirty.push_back(f);
    }
    void eval(int gi) {
        const Gate &g = gates[gi];
        V o;
        n_eval++;
        if (g.kind == COMB) {
            cell_eval(g.type, val.data(), g.in, o);
        } else if (g.kind == FORCE) {
            const V &a = val[g.in[0]];
            o = {(a.c0 | f0[gi]) & ~f1[gi], (a.c1 | f1[gi]) & ~f0[gi]};
        } else {
            const V &d = val[g.in[0]], &en = val[g.in[1]];
            V &q = latch[g.aux];
            W on = en.c1 & ~en.c0, maybe = en.c1 & en.c0;
            q = join(maybe, mux(on, d, q), d);
            o = q;
        }
        set(g.out, o);
    }
    void comb() {
        for (int r = 0; r <= maxrank; r++) {
            for (size_t i = 0; i < queue[r].size(); i++) {
                int g = queue[r][i];
                inq[g] = 0;
                eval(g);
            }
            queue[r].clear();
        }
    }

    bool uniform(const std::vector<V> &a, unsigned &addr) const {
        addr = 0;
        for (size_t j = 0; j < a.size(); j++) {
            int one = a[j].c1[0] & 1, zero = a[j].c0[0] & 1;
            if (one == zero) return false;
            if (any(a[j].c1 ^ (one ? ALL : ZERO)) || any(a[j].c0 ^ (zero ? ALL : ZERO))) return false;
            addr |= (unsigned)one << j;
        }
        return true;
    }
    static bool lane_addr(const std::vector<V> &a, int lane, unsigned &addr) {
        addr = 0;
        for (size_t j = 0; j < a.size(); j++) {
            int one = get(a[j].c1, lane), zero = get(a[j].c0, lane);
            if (one == zero) return false;
            addr |= (unsigned)one << j;
        }
        return true;
    }

    // Port 0 write, then both reads, all at the falling edge of the port clock (the OpenRAM model).
    void ram_fall(int ri, W fall0, W fall1) {
        const Port1 &p = rams[ri];
        RamState &s = ram[ri];
        unsigned wa = ~0u;
        W wrote = ZERO;
        if (any(fall0)) {
            W can_w = fall0 & s.csb0.c0 & s.web0.c0;
            W def_w = can_w & ~s.csb0.c1 & ~s.web0.c1;
            if (any(can_w)) {
                wrote = can_w;
                W unknown = ZERO;  // lanes that may write anywhere: all their words become unknown, once
                for (const V &x : s.addr0) unknown |= x.c0 & x.c1;
                unknown &= can_w;
                if (any(unknown & ~s.dead)) {
                    for (V &cell : s.mem) cell = join(unknown & ~s.dead, cell, VX);
                    s.dead |= unknown;
                }
                can_w &= ~unknown;
                auto write = [&](unsigned a, W lanes, W sure) {
                    for (int b = 0; b < p.width; b++) {
                        const V &m = s.wmask[b / 8 % 4];
                        W can = lanes & m.c1, def = can & sure & ~m.c0;
                        V &cell = s.mem[(size_t)a * p.width + b];
                        cell = join(can & ~def, mux(def, s.din0[b], cell), s.din0[b]);
                        s.dead &= ~def;
                    }
                };
                if (uniform(s.addr0, wa)) {
                    write(wa, can_w, def_w);
                } else {
                    wa = ~0u;
                    for (int l = 0; l < LANES; l++) {
                        unsigned a;
                        if (get(can_w, l) && lane_addr(s.addr0, l, a)) write(a, bit(l), def_w);
                    }
                }
            }
        }
        auto read = [&](const std::vector<V> &addr, W fall, W def_r, const std::vector<int> &dout, W clash) {
            std::vector<V> d(p.width);
            for (int b = 0; b < p.width; b++) d[b] = val[dout[b]];
            unsigned a;
            W known = ZERO;
            if (uniform(addr, a)) {
                known = ALL;
                for (int b = 0; b < p.width; b++) d[b] = mux(fall, s.mem[(size_t)a * p.width + b], d[b]);
                if (a == wa) def_r &= ~clash;
            } else {
                for (int l = 0; l < LANES; l++) {
                    if (!get(fall, l) || !lane_addr(addr, l, a)) continue;
                    known |= bit(l);
                    for (int b = 0; b < p.width; b++) d[b] = mux(bit(l), s.mem[(size_t)a * p.width + b], d[b]);
                }
            }
            W bad = fall & ~(def_r & known);
            for (int b = 0; b < p.width; b++) set(dout[b], join(bad, d[b], VX));
        };
        if (any(fall0)) read(s.addr0, fall0, s.web0.c1 & ~s.web0.c0 & s.csb0.c0 & ~s.csb0.c1, p.dout0, ZERO);
        if (any(fall1)) read(s.addr1, fall1, s.csb1.c0 & ~s.csb1.c1, p.dout1, wrote);
    }

    static void edges(const V &prev, const V &cur, W &def_r, W &may_r) {
        W changed = (prev.c0 ^ cur.c0) | (prev.c1 ^ cur.c1);
        def_r = prev.c0 & ~prev.c1 & cur.c1 & ~cur.c0;
        may_r = prev.c0 & cur.c1 & changed & ~def_r;
    }

    void ram_clock(int ri) {
        const Port1 &p = rams[ri];
        RamState &s = ram[ri];
        V c0 = val[p.clk0], c1 = val[p.clk1];
        W d0, m0, d1, m1, fd0, fm0, fd1, fm1;
        edges(s.pclk0, c0, d0, m0);
        edges(s.pclk1, c1, d1, m1);
        edges({s.pclk0.c1, s.pclk0.c0}, {c0.c1, c0.c0}, fd0, fm0);
        edges({s.pclk1.c1, s.pclk1.c0}, {c1.c1, c1.c0}, fd1, fm1);
        s.pclk0 = c0;
        s.pclk1 = c1;
        auto take = [&](V &reg, int net, W def, W may) { reg = join(may, mux(def, val[net], reg), val[net]); };
        if (any(d0 | m0)) {
            take(s.csb0, p.csb0, d0, m0);
            take(s.web0, p.web0, d0, m0);
            for (int i = 0; i < 4; i++) take(s.wmask[i], p.wmask[i], d0, m0);
            for (int i = 0; i < p.abits; i++) take(s.addr0[i], p.addr0[i], d0, m0);
            for (int i = 0; i < p.width; i++) take(s.din0[i], p.din0[i], d0, m0);
        }
        if (any(d1 | m1)) {
            take(s.csb1, p.csb1, d1, m1);
            for (int i = 0; i < p.abits; i++) take(s.addr1[i], p.addr1[i], d1, m1);
        }
        if (any(fd0 | fm0 | fd1 | fm1)) ram_fall(ri, fd0 | fm0, fd1 | fm1);
    }

    void settle() {
        std::vector<int> work, rwork;
        for (int round = 0;; round++) {
            comb();
            if (dirty.empty() && rlist.empty()) return;
            if (round > 1000) die("no fixed point");
            work.swap(dirty);
            dirty.clear();
            n_round++;
            n_flop += work.size();
            for (int i : work) {
                const Flop &x = flops[i];
                V ck = val[x.clk], q = val[x.q];
                bool async = (x.clr >= 0 && any(val[x.clr].c1)) || (x.pre >= 0 && any(val[x.pre].c1));
                if (!async && !xclk[i] && !any(ck.c1 & (ck.c0 | pclk[i].c0))) {  // no lane can capture
                    pclk[i] = ck;
                    nextq[i] = q;
                    continue;
                }
                W def_r, may_r;
                edges(pclk[i], ck, def_r, may_r);
                pclk[i] = ck;
                W stuck_x = ck.c0 & ck.c1;
                q = join(may_r | stuck_x, mux(def_r, val[x.d], q), val[x.d]);
                xclk[i] = any(stuck_x);
                for (int k = 0; k < 2; k++) {  // preset first, so that clear wins
                    int net = k ? x.clr : x.pre;
                    if (net < 0) continue;
                    const V &a = val[net];
                    V level = k ? V{ALL, ZERO} : V{ZERO, ALL};
                    q = join(a.c1 & a.c0, mux(a.c1 & ~a.c0, level, q), level);
                }
                nextq[i] = q;
            }
            rwork.swap(rlist);
            rlist.clear();
            for (int r : rwork) rdirty[r] = 0;
            for (int r : rwork) ram_clock(r);  // samples the flop outputs of before this round
            for (int i : work) fdirty[i] = 0;
            for (int i : work) set(flops[i].q, nextq[i]);
            work.clear();
            rwork.clear();
        }
    }

    // Fault dropping: a detected lane becomes a copy of the good machine and stops causing events.
    void drop(W lanes) {
        auto f = [&](V &v) {
            v.c0 = (v.c0 & ~lanes) | ((v.c0[0] & 1 ? ALL : ZERO) & lanes);
            v.c1 = (v.c1 & ~lanes) | ((v.c1[0] & 1 ? ALL : ZERO) & lanes);
        };
        for (V &v : val) f(v);
        for (V &v : latch) f(v);
        for (V &v : pclk) f(v);
        for (RamState &s : ram) {
            f(s.pclk0), f(s.pclk1), f(s.csb0), f(s.web0), f(s.csb1);
            for (V &v : s.wmask) f(v);
            for (auto *b : {&s.addr0, &s.din0, &s.addr1, &s.mem})
                for (V &v : *b) f(v);
            s.dead = (s.dead & ~lanes) | ((s.dead[0] & 1 ? ALL : ZERO) & lanes);
        }
        for (size_t i = 0; i < gates.size(); i++) f0[i] &= ~lanes, f1[i] &= ~lanes;
    }

    void start() {
        val[net0] = {ALL, ZERO};
        val[net1] = {ZERO, ALL};
        for (size_t g = 0; g < gates.size(); g++) inq[g] = 1, queue[gates[g].rank].push_back(g);
        for (size_t i = 0; i < flops.size(); i++) mark(i);
        settle();
    }
};

struct Step {
    std::vector<std::pair<int, int>> set;
    int strobe;
};

int main(int argc, char **argv) {
    if (argc < 5) die("usage: fsim MODEL STIM FAULT_IDS OUT [jobs]");
    load(argv[1]);
    int jobs = argc > 5 ? atoi(argv[5]) : 1;
    std::vector<Step> steps;
    std::ifstream sf(argv[2]);
    std::string line;
    while (std::getline(sf, line)) {
        std::istringstream is(line);
        Step s;
        is >> s.strobe;
        std::string name;
        int v;
        while (is >> name >> v) {
            int net = -1;
            for (auto &p : ins)
                if (p.first == name) net = p.second;
            if (net < 0) die(("unknown input " + name).c_str());
            s.set.push_back({net, v});
        }
        steps.push_back(s);
    }
    std::vector<int> ids;
    std::ifstream idf(argv[3]);
    for (int k; idf >> k;) {
        if (k >= (int)fault_site.size() || fault_site[k].first < 0) die("unknown fault id");
        ids.push_back(k);
    }
    int oe = -1, tdo = -1;
    for (size_t i = 0; i < outs.size(); i++) {
        if (outs[i].first == "tdo_oe_o") oe = i;
        if (outs[i].first == "tdo_o") tdo = i;
    }
    int nbatch = std::max(1, ((int)ids.size() + LANES - 2) / (LANES - 1));
    auto run = [&](int b) {
        Sim sim;
        int first = b * (LANES - 1), n = std::min<int>(LANES - 1, ids.size() - first);
        for (int i = 0; i < n; i++) {
            auto [g, stuck] = fault_site[ids[first + i]];
            (stuck ? sim.f1 : sim.f0)[g] |= bit(i + 1);
        }
        W want = ZERO, found = ZERO;
        for (int i = 0; i < n; i++) want |= bit(i + 1);
        std::vector<int> at(LANES, -1), pin(LANES, -1);
        std::string base = std::string(argv[4]) + "." + std::to_string(b);
        FILE *trace = b ? nullptr : fopen((std::string(argv[4]) + ".good").c_str(), "w");
        if (trace) {
            for (auto &p : outs) fprintf(trace, "%s ", p.first.c_str());
            fprintf(trace, "\n");
        }
        sim.start();
        W dropped = ZERO;
        for (size_t t = 0; t < steps.size(); t++) {
            for (auto &s : steps[t].set) sim.set(s.first, s.second ? V{ZERO, ALL} : V{ALL, ZERO});
            sim.settle();
            if (t % 1000 == 999 && any(found & ~dropped)) {
                sim.drop(found);
                dropped = found;
            }
            if (!steps[t].strobe) continue;
            std::string good;
            for (size_t o = 0; o < outs.size(); o++) {
                const V &v = sim.val[outs[o].second];
                int can0 = get(v.c0, 0), can1 = get(v.c1, 0);
                good += can0 && can1 ? 'x' : can1 ? '1' : '0';
                if (can0 == can1) continue;
                W diff = can1 ? (v.c0 & ~v.c1) : (v.c1 & ~v.c0);
                if ((int)o == tdo) {  // TDO counts only while both machines drive it
                    const V &en = sim.val[outs[oe].second];
                    if (!get(en.c1, 0) || get(en.c0, 0)) continue;
                    diff &= en.c1 & ~en.c0;
                }
                W fresh = diff & want & ~found;
                if (!any(fresh)) continue;
                found |= fresh;
                for (int l = 1; l <= n; l++)
                    if (get(fresh, l)) at[l] = t, pin[l] = o;
            }
            if (trace) fprintf(trace, "%zu %s\n", t, good.c_str());
            if (getenv("FSIM_STATS") && t % 500 < 14)
                fprintf(stderr, "t %zu evals %ld flops %ld rounds %ld clock %ld found %d\n", t, n_eval, n_flop, n_round,
                        (long)clock(), __builtin_popcountll(found[0]) + __builtin_popcountll(found[1]) +
                        __builtin_popcountll(found[2]) + __builtin_popcountll(found[3]));
            if (!trace && !any(want & ~found)) break;
        }
        if (trace) fclose(trace);
        FILE *out = fopen(base.c_str(), "w");
        for (int i = 0; i < n; i++)
            fprintf(out, "%d %d %s\n", ids[first + i], at[i + 1], at[i + 1] < 0 ? "-" : outs[pin[i + 1]].first.c_str());
        fclose(out);
    };
    int running = 0, status = 0, bad = 0;
    for (int b = 0; b < nbatch; b++) {
        if (running == jobs) {
            wait(&status);
            bad |= status;
            running--;
        }
        pid_t pid = fork();
        if (pid == 0) {
            run(b);
            _exit(0);
        }
        if (pid < 0) die("fork failed");
        running++;
    }
    while (running--) {
        wait(&status);
        bad |= status;
    }
    if (bad) die("a batch failed");
    FILE *all = fopen(argv[4], "w");
    for (int b = 0; b < nbatch; b++) {
        std::string part = std::string(argv[4]) + "." + std::to_string(b);
        std::ifstream in(part);
        while (std::getline(in, line)) fprintf(all, "%s\n", line.c_str());
        remove(part.c_str());
    }
    fclose(all);
    return 0;
}
