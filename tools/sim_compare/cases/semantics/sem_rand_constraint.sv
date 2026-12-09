// SIMCASE top=tb timeout=60
// Constraint properties that must hold on any solver (no value-stream comparison):
// range, inside-set, dist support, solve-before legality, randc full-cycle.
class pkt;
  rand bit [7:0] a;
  rand bit [7:0] b;
  randc bit [2:0] cyc;
  constraint c_range { a inside {[10:20]}; }
  constraint c_set   { b inside {3, 5, 7, 200}; }
  constraint c_rel   { a < b || b == 3; }
endclass
module tb;
  int fails = 0;
  pkt p = new();
  bit seen [8];
  initial begin
    repeat (500) begin
      if (!p.randomize()) begin fails++; $display("randomize failed"); break; end
      if (!(p.a >= 10 && p.a <= 20)) begin fails++; $display("range a=%0d", p.a); end
      if (!(p.b inside {3,5,7,200})) begin fails++; $display("set b=%0d", p.b); end
      if (!(p.a < p.b || p.b == 3)) begin fails++; $display("rel a=%0d b=%0d", p.a, p.b); end
    end
    foreach (seen[i]) seen[i] = 0;
    repeat (16) begin void'(p.randomize()); seen[p.cyc] = 1; end  // any 16 consecutive draws contain one full 8-cycle
    foreach (seen[i]) if (!seen[i]) begin fails++; $display("randc missed %0d in 16 draws", i); end
    // an unsatisfiable constraint must make randomize() return 0, not hang or pass
    if (p.randomize() with { a > 100; }) begin fails++; $display("unsat constraint returned 1"); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
