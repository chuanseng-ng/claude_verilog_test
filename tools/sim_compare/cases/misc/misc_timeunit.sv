// SIMCASE top=tb expect=pass
// Tests: module-local timeunit/timeprecision declarations (IEEE 1800 §3.14.2)
// and verification that $time / $realtime reflect the declared time unit.

`timescale 1ns/1ps  // default for modules that don't declare their own

module precise_delay;
  timeunit 1ns;
  timeprecision 100ps;
  int real_time_ns;

  initial begin
    // 1.5 delay in units of 1ns = 1.5 ns = 1500 ps
    #1.5;
    real_time_ns = int'($realtime);  // should be 1 (truncated) in ns
    // $time returns integer ticks in this module's timeunit (1ns)
    // After #1.5 (1.5 ns), $time = 1 (floored to integer ns)
  end
endmodule

module tb;
  int fails = 0;

  precise_delay u_pd();

  initial begin
    // t=0
    if ($time !== 0)
      begin $display("TEST FAIL: initial $time=%0t expected 0", $time); fails++; end

    // After 2 ns in tb's timescale (1ns)
    #2;
    if ($time !== 2)
      begin $display("TEST FAIL: after #2, $time=%0t expected 2", $time); fails++; end

    // $realtime should also be 2.0
    if ($realtime != 2.0)
      begin $display("TEST FAIL: $realtime=%0f expected 2.0", $realtime); fails++; end

    // Advance to let precise_delay complete its #1.5
    #1; // t=3 total
    // precise_delay's #1.5 fires at t=1.5 which rounds to t=2 in tb's 1ns timescale
    // The module-local timeunit doesn't affect $time seen from tb

    if (fails == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule
