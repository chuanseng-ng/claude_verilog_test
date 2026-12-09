// SIMCASE top=tb timeout=120
// 10000 draws of dist; check support, every value hit, and weights in_tol 6 sigma binomial tolerance
// (:= weight per value, :/ weight shared over range). Deterministic property: failure probability < 1e-8 per bin.
class c;
  rand int unsigned x;
  rand int unsigned y;
  constraint cx { x dist {0 := 1, 1 := 3, 2 := 6}; }          // p = .1 .3 .6
  constraint cy { y dist {[0:3] :/ 4, 10 := 1}; }             // each of 0..3 = 1/5, 10 = 1/5
endclass
module tb;
  int fails = 0; c o = new();
  int cx[3]; int cy[11];
  localparam int N = 10000;
  function automatic bit in_tol(int n, real p);
    real mean, sd, dev;
    mean = N*p; sd = $sqrt(N*p*(1.0-p));
    dev = n - mean; if (dev < 0) dev = -dev;
    return dev <= 6.0*sd;
  endfunction
  initial begin
    for (int i = 0; i < N; i++) begin
      if (!o.randomize()) begin fails++; break; end
      if (o.x > 2) begin fails++; $display("x=%0d", o.x); end else cx[o.x]++;
      if (!(o.y <= 3 || o.y == 10)) begin fails++; $display("y=%0d", o.y); end else cy[o.y]++;
    end
    $display("x hist %0d %0d %0d  y hist %0d %0d %0d %0d %0d", cx[0], cx[1], cx[2], cy[0], cy[1], cy[2], cy[3], cy[10]);
    if (!in_tol(cx[0], 0.1)) begin fails++; $display("x=0 count %0d", cx[0]); end
    if (!in_tol(cx[1], 0.3)) begin fails++; $display("x=1 count %0d", cx[1]); end
    if (!in_tol(cx[2], 0.6)) begin fails++; $display("x=2 count %0d", cx[2]); end
    for (int v = 0; v <= 3; v++) if (!in_tol(cy[v], 0.2)) begin fails++; $display("y=%0d count %0d", v, cy[v]); end
    if (!in_tol(cy[10], 0.2)) begin fails++; $display("y=10 count %0d", cy[10]); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
