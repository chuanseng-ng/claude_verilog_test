// SIMCASE top=tb expect=pass
// Tests: event data type, ->, @(event), .triggered property.
// Use #0 after fork so child thread registers @(e1) before parent triggers it.

module tb;
  event e1, e2;
  int   counter = 0;
  int   fails   = 0;

  initial begin
    fork
      begin
        @(e1);         // child: wait for e1
        counter = 1;
        -> e2;         // child: signal parent
      end
    join_none

    #0;                // yield so child can register @(e1) wait
    -> e1;             // parent: trigger e1
    @(e2);             // parent: wait for e2

    if (counter !== 1)
      begin $display("TEST FAIL: counter=%0d expected 1", counter); fails++; end

    // .triggered: trigger e1 again, check in the same timestep
    -> e1;
    if (!e1.triggered)
      begin $display("TEST FAIL: e1.triggered should be 1 after ->"); fails++; end

    // Advance time — triggered resets
    #1;
    if (e1.triggered)
      begin $display("TEST FAIL: e1.triggered should be 0 after time advance"); fails++; end

    // Named block event
    begin : blk
      event local_e;
      -> local_e;
      if (!local_e.triggered)
        begin $display("TEST FAIL: local_e.triggered should be 1"); fails++; end
    end

    if (fails == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule
