// SIMCASE top=tb expect=pass
// Tests: fork...join_any scheduling + disable fork.
// Three processes at delays 1, 2, 3. join_any must return at t=1.
// disable fork kills the remaining two; they must NOT complete.

module tb;
  int done1 = 0, done2 = 0, done3 = 0;
  int fails  = 0;

  initial begin
    fork
      begin #1; done1 = 1; end   // completes at t=1
      begin #2; done2 = 1; end   // should be killed
      begin #3; done3 = 1; end   // should be killed
    join_any

    // Immediately after join_any, $time must be 1
    if ($time !== 1)
      begin $display("TEST FAIL: join_any returned at time %0t expected 1", $time); fails++; end
    if (done1 !== 1)
      begin $display("TEST FAIL: done1 should be 1 at join_any"); fails++; end

    disable fork;  // kill the two remaining processes

    // Let time advance past when they would have completed
    #5;

    if (done2 !== 0)
      begin $display("TEST FAIL: done2 should still be 0 after disable fork"); fails++; end
    if (done3 !== 0)
      begin $display("TEST FAIL: done3 should still be 0 after disable fork"); fails++; end

    if (fails == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule
