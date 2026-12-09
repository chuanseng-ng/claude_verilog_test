// SIMCASE top=tb timeout=60
// randc cycles through every value exactly once per cycle (LRM 18.4.2); a constrained randc subset too.
class c;
  randc bit [2:0] a;
endclass
class d;
  randc bit [3:0] b;
  constraint cb { b inside {[3:7]}; }
endclass
module tb;
  int fails = 0; c o = new(); d od = new();
  bit seen[8]; bit seenb[16];
  initial begin
    for (int cyc = 0; cyc < 5; cyc++) begin
      foreach (seen[i]) seen[i] = 0;
      for (int k = 0; k < 8; k++) begin
        if (!o.randomize(a)) begin fails++; break; end
        if (seen[o.a]) begin fails++; $display("cycle %0d repeat a=%0d", cyc, o.a); end
        seen[o.a] = 1;
      end
    end
    for (int cyc = 0; cyc < 5; cyc++) begin
      foreach (seenb[i]) seenb[i] = 0;
      for (int k = 0; k < 5; k++) begin
        if (!od.randomize(b)) begin fails++; break; end
        if (!(od.b inside {[3:7]})) begin fails++; $display("b=%0d", od.b); end
        if (seenb[od.b]) begin fails++; $display("cycle %0d repeat b=%0d", cyc, od.b); end
        seenb[od.b] = 1;
      end
    end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
