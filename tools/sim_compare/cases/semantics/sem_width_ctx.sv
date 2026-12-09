// SIMCASE top=tb timeout=30
// LRM 11.6: context-determined width. The sum is sized by the LHS, so carry is kept.
module tb;
  int fails = 0;
  logic [7:0] a = 8'hFF, b = 8'h01;
  logic [8:0] c;
  logic [7:0] d;
  logic [8:0] e;
  initial begin
    c = a + b;                       if (c !== 9'h100) begin fails++; $display("ctx add c=%h", c); end
    d = a + b;                       if (d !== 8'h00)  begin fails++; $display("trunc d=%h", d); end
    e = (a + b) >> 1;                if (e !== 9'h080) begin fails++; $display("shift ctx e=%h", e); end
    e = {1'b0, a} + {1'b0, b};       if (e !== 9'h100) begin fails++; $display("concat e=%h", e); end
    // Both operands of !== are 8 bits, so a+b is evaluated in 8 bits: carry lost, result 0.
    if (((a + b) >> 8) !== 8'h00) begin fails++; $display("8-bit compare context loses carry"); end
    if ((({1'b0, a} + b) >> 8) !== 9'h001) begin fails++; $display("9-bit operand keeps carry"); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
