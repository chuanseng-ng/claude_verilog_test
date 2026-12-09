// SIMCASE top=tb expect=pass
// Bit-stream operator {<<{x}} and {>>{x}} — LSB-first / MSB-first reversal
module tb;
  int fails = 0;
  initial begin
    // {<<{x}} reverses bit order (LSB-first streaming)
    automatic logic [7:0] orig  = 8'b1010_0001;
    automatic logic [7:0] rev   = {<<{orig}};    // should be 8'b1000_0101
    if (rev !== 8'b1000_0101) begin
      $display("TEST FAIL: {<<{8'b10100001}} expected 8'b10000101, got %08b", rev); fails++;
    end

    // Double-reverse should give original
    begin
      automatic logic [7:0] rev2 = {<<{rev}};
      if (rev2 !== orig) begin
        $display("TEST FAIL: double-reverse expected %08b, got %08b", orig, rev2); fails++;
      end
    end

    // {>>{x}} is MSB-first — same as the original (no-op for single value)
    begin
      automatic logic [7:0] msb = {>>{orig}};
      if (msb !== orig) begin
        $display("TEST FAIL: {>>{x}} should equal original, got %08b", msb); fails++;
      end
    end

    // 16-bit reversal
    begin
      automatic logic [15:0] w16 = 16'hA5C3;
      automatic logic [15:0] r16 = {<<{w16}};
      automatic logic [15:0] rr16 = {<<{r16}};
      if (rr16 !== w16) begin
        $display("TEST FAIL: 16-bit double-reverse failed: %04h vs %04h", rr16, w16); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
