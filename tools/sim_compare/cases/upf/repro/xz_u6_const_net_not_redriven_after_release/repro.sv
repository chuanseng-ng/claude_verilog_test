`timescale 1ns/1ps
module k(input logic sel, output logic o, output logic p);
  assign o = ~sel;          // driven only by a constant tie
  assign p = o & 1'b1;
endmodule
module core(input logic a, output logic y);
  logic m, n, q;
  k u_k(.sel(1'b0), .o(m), .p(n));
  assign q = 1'b1;
  assign y = m & a;
endmodule
module tb;
  import UPF::*;
  logic a = 1; logic y; int s;
  core dut(.a(a), .y(y));
  initial begin
    #1; s = supply_on("/tb/dut/VDD", 1.0); s = supply_on("/tb/dut/VSS", 0.0);
    #5; $display("after on: m=%b n=%b q=%b y=%b", dut.m, dut.n, dut.q, y);
    s = supply_off("/tb/dut/VDD"); #1; $display("off: m=%b n=%b q=%b", dut.m, dut.n, dut.q);
    s = supply_on("/tb/dut/VDD", 1.0); #5; $display("on again: m=%b n=%b q=%b y=%b  (constant-driven nets, no driver event)", dut.m, dut.n, dut.q, y);
    $finish;
  end
endmodule
