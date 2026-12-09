// SIMCASE top=tb timeout=60
// Parameterized classes: type and value params, per-specialization statics, typedef, nested use.
class stack #(type T = int, int DEPTH = 4);
  T data[$];
  static int created = 0;
  function new(); created++; endfunction
  function bit push(T v);
    if (data.size() >= DEPTH) return 0;
    data.push_back(v); return 1;
  endfunction
  function T pop(); return data.pop_back(); endfunction
  function int size(); return data.size(); endfunction
endclass
class wrapper #(type T = int);
  T val;
  function new(T v); val = v; endfunction
  function T get(); return val; endfunction
endclass
typedef stack#(int, 2) s2_t;
typedef stack#(string, 3) ss_t;
module tb;
  int fails = 0;
  s2_t a = new();
  s2_t b = new();
  ss_t c = new();
  stack#(bit [7:0], 4) d = new();
  wrapper#(stack#(int,2)) w;
  initial begin
    if (!a.push(1)) begin fails++; $display("chk line %0d", `__LINE__); end
    if (!a.push(2)) begin fails++; $display("chk line %0d", `__LINE__); end
    if (a.push(3)) begin fails++; $display("depth ignored"); end
    if (a.pop() != 2) begin fails++; $display("chk line %0d", `__LINE__); end
    if (b.size() != 0) begin fails++; $display("instances share state"); end
    // statics are per specialization
    if (s2_t::created != 2) begin fails++; $display("s2 created=%0d", s2_t::created); end
    if (ss_t::created != 1) begin fails++; $display("ss created=%0d", ss_t::created); end
    if (stack#(bit [7:0], 4)::created != 1) begin fails++; $display("d created=%0d", stack#(bit [7:0], 4)::created); end
    void'(c.push("x")); void'(c.push("yy"));
    if (c.pop() != "yy") begin fails++; $display("chk line %0d", `__LINE__); end
    void'(d.push(8'hAB));
    if (d.pop() != 8'hAB) begin fails++; $display("chk line %0d", `__LINE__); end
    w = new(a);
    if (w.get().size() != 1) begin fails++; $display("nested get size"); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
