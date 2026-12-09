module ret_reg(input logic clk, input logic [3:0] d, output logic [3:0] q);
  logic [3:0] r; logic [7:0] w; int i; logic signed [11:0] sg;
  always_ff @(posedge clk) begin r <= d; w <= {d,d}; i <= 7; sg <= -3; end
  assign q = r;
endmodule
module top;
  logic clk = 0; always #5 clk = ~clk;
  logic [3:0] d = 4'h9, q;
  ret_reg u_ret(.clk(clk), .d(d), .q(q));
  localparam W = $bits(u_ret.r);
  logic [W-1:0] sh_p;
  var type(u_ret.r) sh_t;
  var type(u_ret.w) sh_t2;
  var type(u_ret.i) sh_t3;
  var type(u_ret.sg) sh_t4;
  initial begin #12; sh_p = u_ret.r; sh_t = u_ret.r; sh_t2 = u_ret.w; sh_t3 = u_ret.i; sh_t4=u_ret.sg;
    $display("W=%0d sh_p=%h sh_t=%h(%0d) sh_t2=%h(%0d) i=%0d sg=%0d", W, sh_p, sh_t, $bits(sh_t), sh_t2, $bits(sh_t2), sh_t3, sh_t4);
    force u_ret.r = 4'hx; #1 $display("forced r=%b", u_ret.r);
    u_ret.r = 4'h3; $display("assign while forced r=%b", u_ret.r);
    release u_ret.r; $display("after release r=%b", u_ret.r);
    u_ret.r = sh_t; $display("restored r=%b", u_ret.r);
    $finish; end
endmodule
