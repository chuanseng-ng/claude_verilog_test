module ret_reg(input logic clk, input logic [3:0] d, output logic [3:0] q);
  logic [3:0] r; logic [7:0] w;
  always_ff @(posedge clk) begin r <= d; w <= {d,d}; end
  assign q = r;
endmodule
module top;
  logic clk = 0; always #5 clk = ~clk;
  logic [3:0] d = 4'h9, q;
  ret_reg u_ret(.clk(clk), .d(d), .q(q));
  // glue-style: shadow sized from hierarchical refs
  logic [$bits(u_ret.r)-1:0] sh_r;
  logic [$bits(u_ret.w)-1:0] sh_w;
  initial begin #12; sh_r = u_ret.r; sh_w = u_ret.w; $display("bits r=%0d w=%0d sh_r=%h sh_w=%h", $bits(u_ret.r), $bits(u_ret.w), sh_r, sh_w); $finish; end
endmodule
