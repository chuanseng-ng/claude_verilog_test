// SIMCASE top=tb expect=pass
// Tests: 'parameter type T' (type parameters, IEEE 1800 §6.20.3)
// Two instances with T=logic[15:0] and T=int; verify $bits and value round-trip.

module typed_reg #(parameter type T = logic [7:0]) (
  input  logic clk,
  input  T     d,
  output T     q,
  output int   width_out
);
  always_ff @(posedge clk) q <= d;
  assign width_out = $bits(T);
endmodule

module tb;
  logic clk = 0;
  logic [15:0] d16, q16;
  int          d_int, q_int;
  int          w16, w_int;

  typed_reg #(.T(logic [15:0])) u16(.clk(clk), .d(d16), .q(q16), .width_out(w16));
  typed_reg #(.T(int))          uint(.clk(clk), .d(d_int), .q(q_int), .width_out(w_int));

  always #5 clk = ~clk;

  int fails = 0;

  initial begin
    d16  = 16'hABCD;
    d_int = 42;
    @(posedge clk); #1;

    if (w16 !== 16)
      begin $display("TEST FAIL: w16=%0d expected 16", w16); fails++; end
    if (w_int !== 32)
      begin $display("TEST FAIL: w_int=%0d expected 32", w_int); fails++; end
    if (q16 !== 16'hABCD)
      begin $display("TEST FAIL: q16=%0h expected ABCD", q16); fails++; end
    if (q_int !== 42)
      begin $display("TEST FAIL: q_int=%0d expected 42", q_int); fails++; end

    if (fails == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule
