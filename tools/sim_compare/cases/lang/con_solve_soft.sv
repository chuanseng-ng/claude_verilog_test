// SIMCASE top=tb timeout=60
// solve-before (legality only), soft constraint overridden by hard / inline with, soft kept when satisfiable.
class c;
  rand bit [3:0] a, b;
  rand bit [7:0] s;
  constraint c_sb { solve a before b; b > a; }
  constraint c_soft { soft s == 42; }
endclass
module tb;
  int fails = 0; c o = new();
  initial begin
    repeat (500) begin
      if (!o.randomize()) begin fails++; $display("rand failed"); break; end
      if (!(o.b > o.a)) begin fails++; $display("a=%0d b=%0d", o.a, o.b); end
      if (o.s != 42) begin fails++; $display("soft s=%0d", o.s); end
    end
    repeat (200) begin
      if (!o.randomize() with { s inside {[1:10]}; }) begin fails++; $display("soft override failed"); break; end
      if (!(o.s inside {[1:10]})) begin fails++; $display("override s=%0d", o.s); end
    end
    // soft conflicting with another soft: higher priority (later) wins when both can't hold
    if (!o.randomize() with { soft s == 7; }) begin fails++; $display("chk line %0d", `__LINE__); end
    if (o.s != 7) begin fails++; $display("inline soft priority s=%0d", o.s); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
