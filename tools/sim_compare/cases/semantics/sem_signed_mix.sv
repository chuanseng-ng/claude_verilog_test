// SIMCASE top=tb timeout=30
// LRM 11.8: mixing signed and unsigned operands makes the expression unsigned.
module tb;
  int fails = 0;
  logic signed [7:0] s = -8'sd1;
  logic        [7:0] u = 8'd1;
  logic signed [3:0] s4 = -4'sd2;
  logic        [7:0] w;
  initial begin
    if ((s < u) !== 1'b0) begin fails++; $display("mix compare: signed -1 < unsigned 1 must be 0"); end
    if ((s4 < 4'sd1) !== 1'b1) begin fails++; $display("signed compare"); end
    w = s4;                                   // sign-extends to 8 bits
    if (w !== 8'hFE) begin fails++; $display("sign-extension w=%h", w); end
    w = {{4{s4[3]}}, s4};
    if (w !== 8'hFE) begin fails++; $display("replicate"); end
    if ((-3 / 2) !== -1) begin fails++; $display("div trunc toward zero"); end
    if ((-3 % 2) !== -1) begin fails++; $display("mod sign follows dividend"); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
