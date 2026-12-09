module blk(input logic clk, input logic [3:0] d, output logic [3:0] q);
  always @(posedge clk) q <= d;
endmodule
module top;
  import UPF::*;
  logic clk = 0; logic [3:0] d = 4'h5; logic [3:0] q;
  blk u_b(.clk(clk), .d(d), .q(q));
  always #5 clk = ~clk;
  initial begin
    int st;
    #1;
    st = supply_on("VDD", 1.0);  $display("VDD -> %0d", st);
    st = supply_on("/top/VDD", 1.0); $display("/top/VDD -> %0d", st);
    st = supply_on("top/VDD", 1.0); $display("top/VDD -> %0d", st);
    st = supply_on("top.VDD", 1.0); $display("top.VDD -> %0d", st);
    st = supply_on("/VDD", 1.0); $display("/VDD -> %0d", st);
    #20; $display("TEST PASS"); $finish;
  end
endmodule
