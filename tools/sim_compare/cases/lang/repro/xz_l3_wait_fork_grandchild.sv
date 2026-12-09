// SIMCASE top=tb timeout=30
// IEEE 1800-2017 9.6.1: "wait fork" blocks until all IMMEDIATE child subprocesses complete (descendants excluded).
// The inner join_none grandchild (#10) must NOT be waited for; done is still 0 right after wait fork.
module tb;
  int done = 0;
  initial begin
    fork
      begin fork #10 done++; join_none end
    join
    wait fork;
    if (done != 0) $display("TEST FAIL: wait fork waited for a grandchild (done=%0d at t=%0t)", done, $time);
    else begin
      #20;
      if (done == 1) $display("TEST PASS"); else $display("TEST FAIL: grandchild never ran done=%0d", done);
    end
    $finish;
  end
endmodule
