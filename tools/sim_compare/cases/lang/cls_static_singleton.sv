// SIMCASE top=tb timeout=60
// forward typedef, static members/methods across inheritance, singleton pattern, constructor order (super.new first), static task with explicit lifetime, class constants.
typedef class node;
class node;
  node next;
  static int live = 0;
  int id;
  function new(int id); this.id = id; live++; endfunction
endclass
class cfg;
  static cfg inst;
  const int MAGIC = 42;
  static local int ctor_calls = 0;
  string name;
  protected function new(); ctor_calls++; name = "cfg"; endfunction
  static function cfg get(); if (inst == null) inst = new(); return inst; endfunction
  static function int calls(); return ctor_calls; endfunction
endclass
class pa; static string log = ""; function new(); log = {log, "pa "}; endfunction endclass
class pb extends pa; function new(); super.new(); log = {log, "pb "}; endfunction endclass
class pc extends pb; function new(); super.new(); log = {log, "pc"}; endfunction endclass
class cnt_a; static int n; static function void inc(); n++; endfunction endclass
class cnt_b extends cnt_a; endclass
module tb;
  int fails = 0;
  node h, t;
  cfg c1, c2;
  pc x;
  initial begin
    h = new(1); h.next = new(2); h.next.next = new(3);
    t = h; begin int s = 0; while (t != null) begin s += t.id; t = t.next; end if (s != 6) begin fails++; $display("list sum %0d", s); end end
    if (node::live != 3) begin fails++; $display("live %0d", node::live); end
    c1 = cfg::get(); c2 = cfg::get();
    if (c1 != c2) begin fails++; $display("singleton broke"); end
    if (cfg::calls() != 1) begin fails++; $display("ctor calls %0d", cfg::calls()); end
    if (c1.MAGIC != 42) begin fails++; $display("const"); end
    x = new();
    if (pa::log != "pa pb pc") begin fails++; $display("ctor order [%s]", pa::log); end
    cnt_a::inc(); cnt_b::inc();
    if (cnt_a::n != 2 || cnt_b::n != 2) begin fails++; $display("static shared with derived: %0d %0d", cnt_a::n, cnt_b::n); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
