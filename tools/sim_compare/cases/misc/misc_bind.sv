// SIMCASE top=tb expect=pass
// Tests: bind directive for assertion/checker insertion
// If bind is unsupported the tool will produce a compile ERROR — that is the data point.

module dut(input logic clk, input logic in_sig, output logic out_sig);
  always_ff @(posedge clk)
    out_sig <= in_sig;
endmodule

// Checker module to be bound into dut
module chk(input logic clk, input logic sig);
  logic prev;
  always_ff @(posedge clk)
    prev <= sig;
  // Just record that we were connected — no failing assertion
endmodule

// Bind chk into every instance of dut
bind dut chk chk_inst(.clk(clk), .sig(out_sig));

module tb;
  logic clk = 0, in_v = 0, out_v;

  dut u(.clk(clk), .in_sig(in_v), .out_sig(out_v));

  always #5 clk = ~clk;

  initial begin
    @(posedge clk); in_v = 1;
    @(posedge clk); @(posedge clk);
    if (out_v !== 1'b1)
      $display("TEST FAIL: out_v expected 1 got %b", out_v);
    else
      $display("TEST PASS");
    $finish;
  end
endmodule
