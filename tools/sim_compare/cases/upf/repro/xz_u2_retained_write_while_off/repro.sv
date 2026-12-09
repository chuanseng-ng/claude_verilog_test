`timescale 1ns/1ps
module ret_reg(input logic clk, input logic we, input logic [3:0] d, output logic [3:0] q);
  logic [3:0] r;
  always_ff @(posedge clk) if (we) r <= d;
  assign q = r;
endmodule
module dut(input logic clk, input logic we, input logic save, input logic restore, input logic [3:0] d, output logic [3:0] q);
  ret_reg u_ret(.clk(clk), .we(we), .d(d), .q(q));
endmodule
module tb;
  import UPF::*;
  logic clk = 0, we = 0, save = 0, restore = 0; logic [3:0] d = 0, q;
  dut u(.clk(clk), .we(we), .save(save), .restore(restore), .d(d), .q(q));
  always #5 clk = ~clk;
`ifdef XEZIM
  `define P(n) {"/tb/u/", n}
`elsif VCS
  `define P(n) {"tb/u/", n}
`else
  `define P(n) {"/tb/u/", n}
`endif
  initial begin
    int s;
    #1; s = supply_on(`P("VDD"), 1.0); s = supply_on(`P("VSS"), 0.0); s = supply_on(`P("VDD_SW"), 1.0);
    @(posedge clk); #1 d = 4'ha; we = 1; @(posedge clk); #1 we = 0;
    $display("before off: q=%b", q);
    save = 1; @(posedge clk); #1 save = 0;
    s = supply_off(`P("VDD_SW")); #1;
    d = 4'h3; we = 1; repeat (2) @(posedge clk); #1 we = 0;   // write attempted while the domain is powered down
    s = supply_on(`P("VDD_SW"), 1.0); #1;
    restore = 1; @(posedge clk); #1 restore = 0;
    $display("after power-up: q=%b (expected 1010: retained value, the write while off must not land)", q);
    if (q === 4'ha) $display("TEST PASS"); else $display("TEST FAIL: q=%b", q);
    $finish;
  end
endmodule
