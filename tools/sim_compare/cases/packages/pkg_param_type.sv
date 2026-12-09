// SIMCASE top=tb expect=pass
// Package with parameter type definitions; use in a parameterized module
package bus_pkg;
  parameter int BUS_W = 32;
  typedef logic [BUS_W-1:0] bus_t;
endpackage

import bus_pkg::bus_t;

module bus_reg(output bus_t q, input bus_t d, input logic clk);
  always_ff @(posedge clk) q <= d;
endmodule

module tb;
  logic clk;
  bus_pkg::bus_t din, dout;
  bus_reg u_reg(.q(dout), .d(din), .clk(clk));

  initial clk = 0;
  always #5 clk = ~clk;

  initial begin
    din = 32'hDEAD_BEEF;
    @(posedge clk);
    #1;
    if (dout === 32'hDEAD_BEEF)
      $display("TEST PASS");
    else
      $display("TEST FAIL: dout=%0h", dout);
    $finish;
  end
endmodule
