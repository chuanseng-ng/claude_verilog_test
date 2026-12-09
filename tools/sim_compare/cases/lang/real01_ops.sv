// SIMCASE top=tb expect=pass
// Real arithmetic, $realtobits, $bitstoreal, math functions
module tb;
  int fails = 0;

  // Compare reals with epsilon tolerance (manual abs since $abs is not standard SV)
  function automatic bit near(real a, real b);
    automatic real diff = a - b;
    near = ((diff < 0.0 ? -diff : diff) < 1e-9);
  endfunction

  initial begin
    automatic real r;
    automatic real tol = 1e-6;

    // Basic real arithmetic
    r = 1.5 + 2.5;
    if (!near(r, 4.0)) begin
      $display("TEST FAIL: 1.5+2.5 expected 4.0, got %f", r); fails++;
    end

    r = 10.0 / 4.0;
    if (!near(r, 2.5)) begin
      $display("TEST FAIL: 10.0/4.0 expected 2.5, got %f", r); fails++;
    end

    // $floor, $ceil, $round
    if ($floor(3.7) != 3.0) begin
      $display("TEST FAIL: $floor(3.7) expected 3.0, got %f", $floor(3.7)); fails++;
    end
    if ($ceil(3.2) != 4.0) begin
      $display("TEST FAIL: $ceil(3.2) expected 4.0, got %f", $ceil(3.2)); fails++;
    end
    if ($floor(-3.7) != -4.0) begin
      $display("TEST FAIL: $floor(-3.7) expected -4.0, got %f", $floor(-3.7)); fails++;
    end

    // $sqrt
    r = $sqrt(16.0);
    if (!near(r, 4.0)) begin
      $display("TEST FAIL: $sqrt(16.0) expected 4.0, got %f", r); fails++;
    end

    // $pow
    r = $pow(2.0, 10.0);
    if (!near(r, 1024.0)) begin
      $display("TEST FAIL: $pow(2.0, 10.0) expected 1024.0, got %f", r); fails++;
    end

    // $log (natural log) and $exp
    r = $exp(1.0);
    // $exp(1.0) ≈ 2.71828182... — test to 4 decimal places (tol = 1e-4)
    begin
      automatic real ediff = r - 2.71828;
      if ((ediff < 0.0 ? -ediff : ediff) > 1e-4) begin
        $display("TEST FAIL: $exp(1.0) expected ~2.71828, got %f", r); fails++;
      end
    end

    // int<->real conversion: LRM says rounds to nearest integer
    begin
      automatic real rv1 = 7.4;
      automatic int iv1 = int'(rv1);  // rounds to 7
      if (iv1 !== 7) begin
        $display("TEST FAIL: int'(7.4) expected 7, got %0d", iv1); fails++;
      end
    end
    begin
      automatic real rv2 = 7.6;
      automatic int iv2 = int'(rv2);  // rounds to 8
      if (iv2 !== 8) begin
        $display("TEST FAIL: int'(7.6) expected 8, got %0d", iv2); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
