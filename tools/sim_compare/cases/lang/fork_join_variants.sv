// SIMCASE top=tb timeout=60
// fork..join waits all; join_any returns at first; join_none returns immediately; wait fork waits for all children;
// disable fork kills; automatic loop var capture in fork inside for loop.
module tb;
  int fails = 0;
  int done, t;
  int cap[4];
  initial begin
    t = $time;
    fork #3 done++; #7 done++; #5 done++; join
    if ($time - t != 7 || done != 3) begin fails++; $display("join t=%0t done=%0d", $time - t, done); end
    done = 0; t = $time;
    fork #3 done++; #7 done++; #5 done++; join_any
    if ($time - t != 3 || done != 1) begin fails++; $display("join_any t=%0t done=%0d", $time - t, done); end
    wait fork;
    if ($time - t != 7 || done != 3) begin fails++; $display("wait fork t=%0t done=%0d", $time - t, done); end
    done = 0; t = $time;
    fork #3 done++; #7 done++; join_none
    if ($time != t || done != 0) begin fails++; $display("join_none blocked"); end
    #4; if (done != 1) begin fails++; $display("chk line %0d", `__LINE__); end
    wait fork; if (done != 2 || $time - t != 7) begin fails++; $display("join_none+wait fork"); end
    // disable fork
    done = 0;
    fork #3 done++; #50 done += 100; join_any
    disable fork;
    #100;
    if (done != 1) begin fails++; $display("disable fork done=%0d", done); end
    // per-iteration capture
    for (int i = 0; i < 4; i++) begin
      automatic int j = i;
      fork cap[j] = j * 10; join_none
    end
    wait fork;
    for (int i = 0; i < 4; i++) if (cap[i] != i*10) begin fails++; $display("cap[%0d]=%0d", i, cap[i]); end
    // nested fork + wait fork only waits children of the calling process
    done = 0;
    fork
      begin fork #10 done++; join_none end
    join
    if (done != 0) begin fails++; $display("chk line %0d", `__LINE__); end
    wait fork;   // LRM 9.6.1: waits for IMMEDIATE children only; the join_none grandchild (#10) is not waited for
    if (done != 0) begin fails++; $display("nested wait fork waited for a grandchild, done=%0d", done); end
    #20;
    if (done != 1) begin fails++; $display("grandchild never ran, done=%0d", done); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
