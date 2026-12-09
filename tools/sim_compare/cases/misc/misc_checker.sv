// SIMCASE top=tb expect=pass
// Tests: checker construct (IEEE 1800 §17.3).
// A compile ERROR from any simulator means checker is unsupported there.
// Keep valid high throughout so the hold property never fires — TEST PASS
// means the checker compiled, instantiated, and ran without tool crash.

checker hold_checker(logic clk, logic valid);
  property p_hold;
    @(posedge clk) valid |-> ##1 valid;
  endproperty
  ap_hold: assert property (p_hold);
endchecker

module tb;
  logic clk = 0, valid = 1;

  hold_checker hc(.clk(clk), .valid(valid));

  always #5 clk = ~clk;

  initial begin
    repeat(10) @(posedge clk);  // valid stays 1 — no violation
    $display("TEST PASS");
    $finish;
  end
endmodule
