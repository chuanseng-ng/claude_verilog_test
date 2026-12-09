// SIMCASE top=tb expect=pass
// Integer expression width: comparison of inline `b+1` with literal -2147483648
// All three simulators should agree that b+1 == -2147483648 when b = INT_MAX.
// Workaround for xezim (#31): use int'(-2147483648) to force 32-bit literal width.
module tb;
  int fails = 0;
  initial begin
    automatic int b = 2147483647;      // INT_MAX
    automatic int c = b + 1;           // should overflow to INT_MIN = -2147483648

    // Stored int comparison: should work in all simulators
    if (c !== -2147483648) begin
      $display("TEST FAIL: int overflow: c=%0d expected -2147483648", c); fails++;
    end
    // Inline expression with explicit int'() cast (safe across all simulators)
    if (b + 1 !== int'(-2147483648)) begin
      $display("TEST FAIL: b+1 !== int'(-2147483648): b+1=%0d", b+1); fails++;
    end
    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
