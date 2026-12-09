// SIMCASE top=tb expect=pass
// event data type: ->, @(), .triggered
// Note: fork...join_none threads do not start until parent yields (IEEE 1800 §9.3.2).
// Must advance time before triggering so threads reach @(e1) first.
module tb;
  event e1;
  int cnt;
  int fails = 0;

  initial begin
    cnt = 0;
    fork
      begin @(e1); cnt++; end
      begin @(e1); cnt++; end
    join_none
    // Allow fork threads to start and suspend at @(e1) before triggering
    #1;
    // Check .triggered before trigger: should be 0
    if (e1.triggered) begin
      $display("TEST FAIL: e1.triggered true before trigger"); fails++;
    end
    ->e1;
    // In the same time step immediately after trigger, .triggered should be true
    if (!e1.triggered) begin
      $display("TEST FAIL: e1.triggered false immediately after ->e1"); fails++;
    end
    #0; // yield to allow waiting threads to run
    if (cnt !== 2) begin
      $display("TEST FAIL: cnt=%0d, expected 2 (both threads should wake)", cnt); fails++;
    end
    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
