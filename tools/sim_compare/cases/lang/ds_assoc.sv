// SIMCASE top=tb timeout=60
// Associative arrays: int/string/wildcard-like index, exists/delete/num/size, first/next/last/prev, foreach order,
// default read value, array-of-queues, reduction methods.
module tb;
  int fails = 0;
  int a[int];
  int s[string];
  int qa[int][$];
  bit [7:0] k8[bit [7:0]];
  int k, cnt, prev;
  string ks;
  initial begin
    a[5] = 50; a[1] = 10; a[9] = 90; a[-3] = 30;
    if (a.num() != 4 || a.size() != 4) begin fails++; $display("chk line %0d", `__LINE__); end
    if (!a.exists(5) || a.exists(6)) begin fails++; $display("chk line %0d", `__LINE__); end
    if (a[6] != 0) begin fails++; $display("read of missing = %0d", a[6]); end
    if (a.exists(6)) begin fails++; $display("read created entry"); end   // reads of nonexistent entries must not allocate
    if (!a.first(k) || k != -3) begin fails++; $display("first=%0d", k); end
    prev = k; cnt = 1;
    while (a.next(k)) begin if (k <= prev) begin fails++; $display("order"); end prev = k; cnt++; end
    if (cnt != 4 || prev != 9) begin fails++; $display("chk line %0d", `__LINE__); end
    if (!a.last(k) || k != 9) begin fails++; $display("chk line %0d", `__LINE__); end
    if (!a.prev(k) || k != 5) begin fails++; $display("chk line %0d", `__LINE__); end
    a.delete(5); if (a.num() != 3 || a.exists(5)) begin fails++; $display("chk line %0d", `__LINE__); end
    if (a.sum() != 130) begin fails++; $display("sum=%0d", a.sum()); end
    a.delete(); if (a.num() != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    s["x"] = 1; s["yy"] = 2; s["a"] = 3;
    if (!s.first(ks) || ks != "a") begin fails++; $display("sfirst=%s", ks); end
    if (!s.next(ks) || ks != "x") begin fails++; $display("chk line %0d", `__LINE__); end
    if (!s.next(ks) || ks != "yy") begin fails++; $display("chk line %0d", `__LINE__); end
    if (s.next(ks)) begin fails++; $display("chk line %0d", `__LINE__); end
    foreach (s[i]) cnt += s[i];
    qa[1].push_back(4); qa[1].push_back(5); qa[2].push_back(6);
    if (qa[1].size() != 2 || qa[2][0] != 6) begin fails++; $display("chk line %0d", `__LINE__); end
    k8[8'hFF] = 8'h12; if (k8[8'hFF] != 8'h12) begin fails++; $display("chk line %0d", `__LINE__); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
