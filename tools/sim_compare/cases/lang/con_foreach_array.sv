// SIMCASE top=tb timeout=60
// foreach on fixed/dynamic/queue arrays, size constraint, unique, sum() reduction, 2-D foreach.
class c;
  rand bit [7:0] fa[6];
  rand bit [7:0] da[];
  rand bit [7:0] q[$];
  rand bit [3:0] m[3][3];
  constraint c_sz { da.size() inside {[3:8]}; q.size() == 4; }
  constraint c_fa { foreach (fa[i]) fa[i] inside {[10:20]}; unique {fa}; }
  constraint c_da { foreach (da[i]) if (i > 0) da[i] > da[i-1]; da[0] >= 1; }
  constraint c_q  { foreach (q[i]) q[i] == i * 3; }
  constraint c_m  { foreach (m[i,j]) m[i][j] == i + j; }
endclass
module tb;
  int fails = 0; c o = new();
  initial begin
    repeat (200) begin
      if (!o.randomize()) begin fails++; $display("rand failed"); break; end
      if (o.da.size() < 3 || o.da.size() > 8) begin fails++; $display("da size %0d", o.da.size()); end
      foreach (o.fa[i]) begin
        if (!(o.fa[i] inside {[10:20]})) begin fails++; $display("fa[%0d]=%0d", i, o.fa[i]); end
        for (int j = i+1; j < 6; j++) if (o.fa[i] == o.fa[j]) begin fails++; $display("not unique %0d %0d", i, j); end
      end
      foreach (o.da[i]) if (i > 0 && !(o.da[i] > o.da[i-1])) begin fails++; $display("da not increasing"); end
      if (o.da[0] < 1) begin fails++; $display("chk line %0d", `__LINE__); end
      if (o.q.size() != 4) begin fails++; $display("chk line %0d", `__LINE__); end
      foreach (o.q[i]) if (o.q[i] != i*3) begin fails++; $display("q[%0d]=%0d", i, o.q[i]); end
      foreach (o.m[i,j]) if (o.m[i][j] != i+j) begin fails++; $display("m[%0d][%0d]=%0d", i, j, o.m[i][j]); end
    end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
