// SIMCASE top=tb expect=pass
// Hierarchical name access into a generate block instance
module reg_bit(output logic q, input logic d, input logic clk);
  always_ff @(posedge clk) q <= d;
endmodule

module reg8(output logic [7:0] q, input logic [7:0] d, input logic clk);
  genvar gi;
  generate
    for (gi = 0; gi < 8; gi++) begin : g_bit
      reg_bit u(.q(q[gi]), .d(d[gi]), .clk(clk));
    end
  endgenerate
endmodule

module tb;
  logic clk;
  logic [7:0] d, q;
  reg8 u_r8(.q(q), .d(d), .clk(clk));

  initial clk = 0;
  always #5 clk = ~clk;

  initial begin
    d = 8'hA5;
    @(posedge clk); #1;
    // verify via hierarchical reference into the generate block
    if (q === 8'hA5 && u_r8.g_bit[0].u.q === 1'b1 && u_r8.g_bit[7].u.q === 1'b1)
      $display("TEST PASS");
    else
      $display("TEST FAIL: q=%0h bit0=%0b bit7=%0b", q, u_r8.g_bit[0].u.q, u_r8.g_bit[7].u.q);
    $finish;
  end
endmodule
