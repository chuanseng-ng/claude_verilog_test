// SIMCASE top=tb expect=pass
// $urandom, $urandom_range, $random, srandom/seed
module tb;
  int fails = 0;
  initial begin
    // $urandom: returns unsigned 32-bit value
    begin
      automatic logic [31:0] u;
      u = $urandom();
      // No specific value, just check it's a valid 32-bit value
      // Run several times and check we get some variation (not stuck at 0)
      begin
        automatic int nonzero = 0;
        for (int i = 0; i < 20; i++) begin
          if ($urandom() != 32'h0) nonzero++;
        end
        if (nonzero === 0) begin
          $display("TEST FAIL: $urandom always returned 0 (suspicious)"); fails++;
        end
      end
    end

    // $urandom_range(hi, lo): returns value in [lo, hi]
    begin
      automatic int in_range = 1;
      for (int i = 0; i < 100; i++) begin
        automatic int v = $urandom_range(10, 5);
        if (v < 5 || v > 10) begin
          in_range = 0;
          $display("TEST FAIL: $urandom_range(10,5) returned %0d (out of [5,10])", v);
          fails++;
          break;
        end
      end
    end

    // $urandom_range with same value: should always return that value
    begin
      automatic int v = $urandom_range(42, 42);
      if (v !== 42) begin
        $display("TEST FAIL: $urandom_range(42,42) expected 42, got %0d", v); fails++;
      end
    end

    // Seeded random: same seed gives same sequence
    begin
      automatic int s1, s2;
      void'($urandom(123));  // seed the RNG
      s1 = $urandom();
      void'($urandom(123));  // re-seed
      s2 = $urandom();
      if (s1 !== s2) begin
        $display("TEST FAIL: seeded $urandom not deterministic: %0d vs %0d", s1, s2); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
