// SIMCASE top=tb timeout=60
// Dynamic arrays: new[n], new[n](src) copy-grow, size(), delete(), assignment copy semantics, 2-D dynamic, reduction/ordering methods.
module tb;
  int fails = 0;
  int d[], e[], f[];
  bit [7:0] m[][];
  int tot;
  initial begin
    if (d.size() != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    d = new[4];
    foreach (d[i]) d[i] = i + 1;
    e = new[6](d);
    if (e.size() != 6 || e[3] != 4 || e[4] != 0) begin fails++; $display("new[](src) e4=%0d", e[4]); end
    f = e;
    f[0] = 99;
    if (e[0] != 1) begin fails++; $display("assign aliases"); end
    d = new[2](d);
    if (d.size() != 2 || d[1] != 2) begin fails++; $display("chk line %0d", `__LINE__); end
    d.delete(); if (d.size() != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    f = '{5, 3, 9, 1};
    f.sort(); if (f[0] != 1 || f[3] != 9) begin fails++; $display("chk line %0d", `__LINE__); end
    f.reverse(); if (f[0] != 9) begin fails++; $display("chk line %0d", `__LINE__); end
    if (f.sum() != 18 || f.product() != 135 || f.xor() != (5^3^9^1)) begin fails++; $display("reductions"); end
    if (f.and() != (5&3&9&1) || f.or() != (5|3|9|1)) begin fails++; $display("chk line %0d", `__LINE__); end
    m = new[2];
    m[0] = new[3]; m[1] = new[2];
    m[0][2] = 8'hA5; m[1][1] = 8'h5A;
    if (m[0].size() != 3 || m[1].size() != 2 || m[0][2] != 8'hA5) begin fails++; $display("chk line %0d", `__LINE__); end
    tot = 0;
    foreach (m[i,j]) tot++;
    if (tot != 5) begin fails++; $display("2-D foreach count %0d", tot); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
