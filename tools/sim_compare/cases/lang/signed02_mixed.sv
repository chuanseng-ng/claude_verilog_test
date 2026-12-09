// SIMCASE top=tb expect=pass
// Signed/unsigned arithmetic: $signed, $unsigned, arithmetic shift, division/modulo
module tb;
  int fails = 0;
  initial begin
    // $signed and $unsigned explicit casts
    automatic logic [7:0] uval = 8'hFF;
    automatic int sv;

    sv = $signed(uval);
    if (sv !== -1) begin
      $display("TEST FAIL: $signed(8'hFF) expected -1, got %0d", sv); fails++;
    end
    begin
      // $unsigned(-1) should produce a bit-pattern of all-ones
      // Compare using logic[31:0] to avoid signed/unsigned comparison warning
      automatic logic [31:0] uv_bits = $unsigned(-1);
      if (uv_bits !== 32'hFFFF_FFFF) begin
        $display("TEST FAIL: $unsigned(-1) expected 32'hFFFFFFFF, got %08h", uv_bits); fails++;
      end
    end

    // Integer division with negatives (truncates toward zero)
    if (-7 / 2 !== -3) begin
      $display("TEST FAIL: -7/2 expected -3, got %0d", -7/2); fails++;
    end
    if (7 / -2 !== -3) begin
      $display("TEST FAIL: 7/-2 expected -3, got %0d", 7/-2); fails++;
    end

    // Modulo (sign follows dividend)
    if (-7 % 2 !== -1) begin
      $display("TEST FAIL: -7%%2 expected -1, got %0d", -7%2); fails++;
    end
    if (7 % -2 !== 1) begin
      $display("TEST FAIL: 7%%-2 expected 1, got %0d", 7%-2); fails++;
    end

    // Arithmetic right shift (>>>): preserves sign for signed
    begin
      automatic int neg = -8;
      automatic int asr = neg >>> 2;   // arithmetic: -8/4 = -2
      if (asr !== -2) begin
        $display("TEST FAIL: -8 >>> 2 expected -2, got %0d", asr); fails++;
      end
    end

    // Logical right shift (>>) for logic type does not sign-extend
    begin
      automatic logic [7:0] lv = 8'b1000_0000;
      automatic logic [7:0] lsr = lv >> 2;    // logical: 0010_0000
      if (lsr !== 8'b0010_0000) begin
        $display("TEST FAIL: logic 0x80>>2 expected 0x20, got %02h", lsr); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
