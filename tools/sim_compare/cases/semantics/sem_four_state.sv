// SIMCASE top=tb timeout=30
// LRM 6.4/11.4: 4-state defaults and X/Z operators. Uninitialised logic is X,
// uninitialised int/bit is 0, === sees X/Z, == yields X.
module tb;
  int fails = 0;
  logic [3:0] u;
  bit   [3:0] bt;
  int         i;
  wire  [3:0] nz;
  initial begin
    if (u !== 4'bxxxx) begin fails++; $display("logic default u=%b", u); end
    if (bt !== 4'b0000) begin fails++; $display("bit default"); end
    if (i !== 0)        begin fails++; $display("int default"); end
    if (nz !== 4'bzzzz) begin fails++; $display("undriven wire nz=%b", nz); end
    if ((4'b1x01 == 4'b1x01) !== 1'bx) begin fails++; $display("== with X must be X"); end
    if ((4'b1x01 === 4'b1x01) !== 1'b1) begin fails++; $display("=== with X"); end
    if ((4'b1z01 ==? 4'b1x01) !== 1'b1) begin fails++; $display("==? wildcard"); end
    if ((1'bx & 1'b0) !== 1'b0) begin fails++; $display("x & 0"); end
    if ((1'bx | 1'b1) !== 1'b1) begin fails++; $display("x | 1"); end
    if ((1'bx ^ 1'b1) !== 1'bx) begin fails++; $display("x ^ 1"); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
