// 3-valued, 64-way bit-parallel stuck-at fault grader of a combinational cut.  Driven by xgrade.py.
// usage: xgrade CUT.net PATTERNS.test OUT.status
// Doc: tm:ch:dft-architecture:21-coverage-goal-decision-8-a-goal-not-a-commitment-a
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <functional>
#include <queue>
#include <stdexcept>
#include <string>
#include <vector>

using u64 = std::uint64_t;

// Known-0 and known-1 lanes.  Both clear means unknown.
struct V {
  u64 z, o;
};

// A BLIF cover: `value` is the output value of the rows.  No row means constant 0.
struct Gate {
  int out;
  char value;
  std::vector<int> in;
  std::vector<std::string> rows;
};

struct Cut {
  int nets = 0;
  std::vector<int> inputs, unknown, observed, sites;
  std::vector<Gate> gates;  // in topological order
};

static void need(bool ok, const std::string& what) {
  if (!ok) throw std::runtime_error(what);
}

static std::vector<int> read_list(std::istream& f) {
  int n = 0;
  need(static_cast<bool>(f >> n), "short net file");
  std::vector<int> v(n);
  for (int& x : v) need(static_cast<bool>(f >> x), "short net file");
  return v;
}

static Gate read_gate(std::istream& f) {
  Gate g;
  g.out = 0;
  int rows = 0;
  need(static_cast<bool>(f >> g.out), "short net file");
  g.in = read_list(f);
  need(static_cast<bool>(f >> g.value >> rows), "short net file");
  g.rows.resize(rows);
  for (auto& r : g.rows) need(static_cast<bool>(f >> r), "short net file");
  return g;
}

static Cut read_cut(const char* path) {
  std::ifstream f(path);
  Cut c;
  need(static_cast<bool>(f >> c.nets), "cannot read the net file");
  c.inputs = read_list(f);
  c.unknown = read_list(f);
  int ng = 0;
  need(static_cast<bool>(f >> ng), "short net file");
  for (int i = 0; i < ng; i++) c.gates.push_back(read_gate(f));
  c.observed = read_list(f);
  c.sites = read_list(f);
  return c;
}

static std::vector<std::string> read_patterns(const char* path, size_t width) {
  std::ifstream f(path);
  need(static_cast<bool>(f), "cannot read the pattern file");
  std::vector<std::string> pats;
  std::string line;
  while (std::getline(f, line)) {
    if (line.empty() || line[0] == '*') continue;
    auto colon = line.find(": ");
    std::string bits = line.substr(colon == std::string::npos ? 0 : colon + 2);
    while (!bits.empty() && (bits.back() == '\r' || bits.back() == ' ')) bits.pop_back();
    need(bits.size() == width, "pattern width " + std::to_string(bits.size()) + " != " + std::to_string(width));
    need(bits.find_first_not_of("01") == std::string::npos, "pattern bit other than 0 and 1");
    pats.push_back(bits);
  }
  return pats;
}

template <class Get>
static V eval_gate(const Gate& g, Get get) {
  u64 one = 0, zero = ~0ULL;
  for (const auto& row : g.rows) {
    u64 match = ~0ULL, miss = 0;
    for (size_t i = 0; i < g.in.size(); i++) {
      if (row[i] == '-') continue;
      V v = get(g.in[i]);
      match &= row[i] == '1' ? v.o : v.z;
      miss |= row[i] == '1' ? v.z : v.o;
    }
    one |= match;
    zero &= miss;
  }
  return g.value == '1' ? V{zero, one} : V{one, zero};
}

class Grader {
 public:
  explicit Grader(const Cut& cut)
      : cut_(cut), fan_(cut.nets), observed_(cut.nets, 0), live_(cut.nets, 0), good_(cut.nets, V{0, 0}),
        bad_(cut.nets, V{0, 0}), stamp_(cut.nets, 0), queued_(cut.gates.size(), 0) {
    for (size_t k = 0; k < cut.gates.size(); k++)
      for (int n : cut.gates[k].in) fan_[n].push_back(static_cast<int>(k));
    for (int n : cut.observed) observed_[n] = live_[n] = 1;
    // only a site in the fan-in of an observed net can be detected
    for (size_t k = cut.gates.size(); k-- > 0;)
      if (live_[cut.gates[k].out])
        for (int n : cut.gates[k].in) live_[n] = 1;
  }

  // Fault-free values of up to 64 patterns.
  void load(const std::vector<std::string>& pats, size_t base) {
    size_t width = std::min<size_t>(64, pats.size() - base);
    mask_ = width == 64 ? ~0ULL : (1ULL << width) - 1;
    for (size_t i = 0; i < cut_.inputs.size(); i++) {
      u64 one = 0;
      for (size_t b = 0; b < width; b++)
        if (pats[base + b][i] == '1') one |= 1ULL << b;
      good_[cut_.inputs[i]] = V{~one & mask_, one};
    }
    for (int n : cut_.unknown) good_[n] = V{0, 0};
    for (const auto& g : cut_.gates) good_[g.out] = eval_gate(g, [&](int n) { return good_[n]; });
  }

  // True if a loaded pattern gives a known value at an observed net that the fault inverts.
  bool detects(int site, int stuck) {
    if (!live_[site]) return false;
    V good = good_[site];
    if (!((stuck ? good.z : good.o) & mask_)) return false;
    ++epoch_;
    queue_ = {};
    if (set_bad(site, stuck ? V{0, ~0ULL} : V{~0ULL, 0})) return true;
    while (!queue_.empty()) {
      const Gate& g = cut_.gates[queue_.top()];
      queue_.pop();
      V v = eval_gate(g, [&](int n) { return stamp_[n] == epoch_ ? bad_[n] : good_[n]; });
      V o = good_[g.out];
      if ((v.z & mask_) == (o.z & mask_) && (v.o & mask_) == (o.o & mask_)) continue;
      if (set_bad(g.out, v)) return true;
    }
    return false;
  }

 private:
  bool set_bad(int net, V v) {
    bad_[net] = v;
    stamp_[net] = epoch_;
    if (observed_[net] && (((good_[net].o & v.z) | (good_[net].z & v.o)) & mask_)) return true;
    for (int k : fan_[net])
      if (queued_[k] != epoch_) {
        queued_[k] = epoch_;
        queue_.push(k);
      }
    return false;
  }

  const Cut& cut_;
  std::vector<std::vector<int>> fan_;
  std::vector<char> observed_, live_;
  std::vector<V> good_, bad_;
  std::vector<u64> stamp_, queued_;
  std::priority_queue<int, std::vector<int>, std::greater<int>> queue_;
  u64 epoch_ = 0, mask_ = 0;
};

// Fault 2s+v is site s stuck at v.
static std::vector<char> grade(const Cut& cut, const std::vector<std::string>& pats) {
  Grader grader(cut);
  std::vector<char> det(2 * cut.sites.size(), 0);
  for (size_t base = 0; base < pats.size(); base += 64) {
    grader.load(pats, base);
    for (size_t k = 0; k < det.size(); k++)
      if (!det[k]) det[k] = grader.detects(cut.sites[k / 2], static_cast<int>(k % 2));
  }
  return det;
}

int main(int argc, char** argv) {
  try {
    need(argc == 4, "usage: xgrade CUT.net PATTERNS.test OUT.status");
    Cut cut = read_cut(argv[1]);
    auto pats = read_patterns(argv[2], cut.inputs.size());
    auto det = grade(cut, pats);
    std::FILE* out = std::fopen(argv[3], "w");
    need(out != nullptr, "cannot write the status file");
    for (size_t k = 0; k < det.size(); k++) std::fprintf(out, "%zu %c\n", k, det[k] ? 'D' : 'N');
    need(std::fclose(out) == 0, "cannot write the status file");
    std::printf("patterns %zu faults %zu detected %td\n", pats.size(), det.size(), std::count(det.begin(), det.end(), 1));
  } catch (const std::exception& e) {
    std::fprintf(stderr, "xgrade: %s\n", e.what());
    return 1;
  }
  return 0;
}
