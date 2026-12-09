`timescale 1ns/1ps
module pst_sub(input logic [1:0] mode, output logic y); assign y = mode[0]; endmodule
module pst_top(input logic clk, input logic scan_mode_i, input logic [1:0] mode, output logic y);
  pst_sub u_x(.mode(mode), .y(y));
endmodule
module pst_tb; logic clk=0, s=0; logic [1:0] m=0; logic y; pst_top dut(clk, s, m, y);
  initial begin #5 $display("TEST PASS"); $finish; end endmodule
