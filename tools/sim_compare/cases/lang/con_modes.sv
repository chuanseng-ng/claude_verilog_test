// SIMCASE top=tb timeout=60
// constraint_mode (per-block, all), rand_mode (per-var, all, query), randomize(null) check-only, randomize(var-list).
class c;
  rand bit [7:0] a, b;
  constraint c_lo { a < 10; }
  constraint c_b  { b > 200; }
endclass
module tb;
  int fails = 0; c o = new();
  bit sawhi;
  initial begin
    if (o.c_lo.constraint_mode() != 1) begin fails++; $display("chk line %0d", `__LINE__); end
    o.c_lo.constraint_mode(0);
    if (o.c_lo.constraint_mode() != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    repeat (200) begin void'(o.randomize()); if (o.a >= 10) sawhi = 1; if (o.b <= 200) begin fails++; $display("b=%0d", o.b); end end
    if (!sawhi) begin fails++; $display("disabled constraint still applied"); end
    o.c_lo.constraint_mode(1);
    repeat (100) begin void'(o.randomize()); if (o.a >= 10) begin fails++; $display("re-enabled a=%0d", o.a); break; end end
    // rand_mode off => variable frozen
    o.a = 5; o.a.rand_mode(0);
    if (o.a.rand_mode() != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    repeat (100) begin void'(o.randomize()); if (o.a != 5) begin fails++; $display("nonrand a changed"); break; end end
    o.a.rand_mode(1);
    // rand_mode(0) on object: nothing changes, randomize() still returns 1
    o.a = 3; o.b = 210; o.rand_mode(0); o.b = 210; o.a = 3;
    if (!o.randomize()) begin fails++; $display("chk line %0d", `__LINE__); end
    if (o.b != 210 || o.a != 3) begin fails++; $display("object rand_mode(0) changed vars"); end
    o.rand_mode(1);
    // check-only
    o.a = 3; o.b = 250;
    if (!o.randomize(null)) begin fails++; $display("randomize(null) valid state returned 0"); end
    o.b = 100;
    if (o.randomize(null)) begin fails++; $display("randomize(null) invalid state returned 1"); end
    if (o.b != 100) begin fails++; $display("randomize(null) modified b"); end
    // arg list: only b randomized
    o.a = 9; void'(o.randomize(b));
    if (o.a != 9) begin fails++; $display("randomize(b) changed a"); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
