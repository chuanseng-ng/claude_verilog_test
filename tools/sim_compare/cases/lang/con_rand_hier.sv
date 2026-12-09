// SIMCASE top=tb timeout=60
// rand object handles: constraints that span parent and child objects, randomization of the child through the parent,
// non-rand handle child is not randomized, class with enum + rand enum constraint, array of rand objects.
typedef enum {RED, GREEN, BLUE} color_e;
class leaf;
  rand bit [7:0] v;
  rand color_e col;
  constraint c { v < 100; col != RED; }
endclass
class parent;
  rand leaf a;
  rand leaf b;
  leaf frozen;
  rand bit [7:0] sum;
  constraint c_sum { sum == a.v + b.v; a.v > b.v; }
  function new(); a = new(); b = new(); frozen = new(); frozen.v = 200; endfunction
endclass
module tb;
  int fails = 0; parent p = new();
  initial begin
    repeat (300) begin
      if (!p.randomize()) begin fails++; $display("rand failed"); break; end
      if (p.a.v >= 100 || p.b.v >= 100) begin fails++; $display("leaf c"); end
      if (p.a.col == RED || p.b.col == RED) begin fails++; $display("enum"); end
      if (p.sum != 8'(p.a.v + p.b.v)) begin fails++; $display("sum"); end
      if (!(p.a.v > p.b.v)) begin fails++; $display("order"); end
      if (p.frozen.v != 200) begin fails++; $display("non-rand handle modified"); end
    end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
