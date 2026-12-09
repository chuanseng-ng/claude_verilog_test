`timescale 1ns/1ps
// Two instances, one always-on, one on a switched supply, with the power
// intent written only with supply sets (no set_domain_supply_net).
module blk(input logic clk, input logic [3:0] d, output logic [3:0] q);
  always @(posedge clk) q <= d;
endmodule
module top;
  import UPF::*;
  logic clk = 0; logic [3:0] d = 4'h5; logic [3:0] qa, qs; int s;
  blk u_aon(.clk(clk), .d(d), .q(qa));
  blk u_sw (.clk(clk), .d(d), .q(qs));
  always #5 clk = (clk === 1'b0);
  initial begin
    #1; s = supply_on("/top/VDD", 1.0); s = supply_on("/top/VSS", 0.0); s = supply_on("/top/VDD_SW", 1.0);
    #1; d = 4'h5; #12; s = supply_off("/top/VDD_SW"); #1;
    $display("qa=%b qs=%b", qa, qs);
    if (qs === 4'bxxxx && qa === 4'h5) $display("TEST PASS"); else $display("TEST FAIL: switched domain not corrupted (supply sets ignored)");
    $finish;
  end
endmodule
