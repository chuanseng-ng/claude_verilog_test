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
    #1; st = supply_on("/top/VDD", 1.0); st = supply_on("/top/VSS", 0.0);
    #20; $display("q=%h", q);
    $display("TEST PASS"); $finish;
  end
endmodule
