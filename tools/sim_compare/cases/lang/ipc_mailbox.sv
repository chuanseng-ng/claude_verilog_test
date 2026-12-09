// SIMCASE top=tb timeout=60
// Bounded/unbounded mailbox: put/get/try_put/try_get/peek/try_peek/num, blocking on full, typed mailbox.
module tb;
  int fails = 0;
  mailbox #(int) mb = new(2);
  mailbox mbu = new();
  mailbox #(string) ms = new();
  int v, n; string s;
  bit put3_done;
  initial begin
    if (mb.num() != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    mb.put(1); mb.put(2);
    if (mb.num() != 2) begin fails++; $display("chk line %0d", `__LINE__); end
    if (mb.try_put(3)) begin fails++; $display("try_put on full succeeded"); end
    fork begin mb.put(3); put3_done = 1; end join_none
    #5;
    if (put3_done) begin fails++; $display("blocking put did not block"); end
    if (!mb.try_peek(v) || v != 1) begin fails++; $display("peek %0d", v); end
    mb.get(v);
    if (v != 1) begin fails++; $display("chk line %0d", `__LINE__); end
    #1;
    if (!put3_done) begin fails++; $display("put not released by get"); end
    mb.get(v); if (v != 2) begin fails++; $display("chk line %0d", `__LINE__); end
    mb.get(v); if (v != 3) begin fails++; $display("fifo order got %0d", v); end
    if (mb.try_get(v)) begin fails++; $display("try_get on empty succeeded"); end
    // unbounded, untyped
    for (int i = 0; i < 100; i++) mbu.put(i);
    if (mbu.num() != 100) begin fails++; $display("chk line %0d", `__LINE__); end
    for (int i = 0; i < 100; i++) begin mbu.get(n); if (n != i) begin fails++; break; end end
    // blocking get released by later put
    fork
      begin ms.get(s); if (s != "late") begin fails++; $display("s=%s", s); end end
      begin #10; ms.put("late"); end
    join
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
