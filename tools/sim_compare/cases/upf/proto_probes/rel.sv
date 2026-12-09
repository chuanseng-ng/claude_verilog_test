`timescale 1ns/1ps
module mux(input logic a, b, sel, output logic o);
  assign o = sel ? b : a;
endmodule
module core(input logic a, output logic y);
  logic m; logic c;
  mux u_m(.a(a), .b(1'b0), .sel(1'b0), .o(m));
  assign y = m;
endmodule
module tb;
  import UPF::*;
  logic a = 0; logic y; int s;
  core dut(.a(a), .y(y));
  initial begin
    #1; s = supply_on("/tb/dut/VDD", 1.0); s = supply_on("/tb/dut/VSS", 0.0);
    #5; $display("after on: dut.m=%b dut.u_m.o=%b y=%b", dut.m, dut.u_m.o, y);
    a = 1; #5; $display("after a toggle: dut.m=%b dut.u_m.o=%b y=%b", dut.m, dut.u_m.o, y);
    s = supply_off("/tb/dut/VDD"); #1; $display("off: m=%b", dut.m);
    s = supply_on("/tb/dut/VDD", 1.0); #5; $display("on again, same inputs: m=%b y=%b", dut.m, y);
    a = 0; #5; $display("a toggle: m=%b y=%b", dut.m, y);
    $finish;
  end
endmodule
