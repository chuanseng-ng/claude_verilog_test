// SIMCASE top=tb expect=pass
// generate-case selecting one of several data-width implementations
module pipe #(parameter int WIDTH = 8)(
  output logic [WIDTH-1:0] out,
  input  logic [WIDTH-1:0] in,
  input  logic             clk
);
  always_ff @(posedge clk) out <= in;
endmodule

module mux_gen #(parameter int SEL = 0)(
  output logic [15:0] dout,
  input  logic [15:0] din,
  input  logic        clk
);
  generate
    case (SEL)
      0: pipe #(.WIDTH(16)) u(.out(dout), .in(din), .clk(clk));
      1: assign dout = din;
      default: assign dout = '0;
    endcase
  endgenerate
endmodule

module tb;
  logic clk;
  logic [15:0] d0, d1, d2;
  logic [15:0] q0, q1, q2;
  mux_gen #(.SEL(0)) u0(.dout(q0), .din(d0), .clk(clk));
  mux_gen #(.SEL(1)) u1(.dout(q1), .din(d1), .clk(clk));
  mux_gen #(.SEL(2)) u2(.dout(q2), .din(d2), .clk(clk));

  initial clk = 0;
  always #5 clk = ~clk;

  initial begin
    d0 = 16'hA1B2; d1 = 16'hC3D4; d2 = 16'hE5F6;
    @(posedge clk); #1;
    if (q0 === 16'hA1B2 && q1 === 16'hC3D4 && q2 === 16'h0000)
      $display("TEST PASS");
    else
      $display("TEST FAIL: q0=%0h q1=%0h q2=%0h", q0, q1, q2);
    $finish;
  end
endmodule
