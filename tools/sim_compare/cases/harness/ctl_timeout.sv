// SIMCASE top=tb timeout=20
// Run-phase hang that a simulator cannot dead-code away: the counter is read by
// a $display that is only reachable after ~3.7e9 iterations.
module tb;
  logic [31:0] cnt = 0;
  always #1 cnt = cnt + 1;
  always @(cnt) if (cnt == 32'hdeadbeef) $display("TEST PASS");
endmodule
