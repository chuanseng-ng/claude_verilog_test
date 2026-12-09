// SIMCASE top=tb expect=pass
// 'inside' operator: set membership and range checks
module tb;
  int fails = 0;
  initial begin
    automatic int x;

    // Basic set membership
    x = 3;
    if (!(x inside {1, 2, 3, 4})) begin
      $display("TEST FAIL: 3 inside {1,2,3,4} should be true"); fails++;
    end
    x = 5;
    if (x inside {1, 2, 3, 4}) begin
      $display("TEST FAIL: 5 inside {1,2,3,4} should be false"); fails++;
    end

    // Range membership [lo:hi]
    x = 7;
    if (!(x inside {[5:10]})) begin
      $display("TEST FAIL: 7 inside [5:10] should be true"); fails++;
    end
    x = 11;
    if (x inside {[5:10]}) begin
      $display("TEST FAIL: 11 inside [5:10] should be false"); fails++;
    end

    // Mixed set + range
    x = 15;
    if (!(x inside {[1:5], 10, [13:17]})) begin
      $display("TEST FAIL: 15 inside {[1:5],10,[13:17]} should be true"); fails++;
    end
    x = 11;
    if (x inside {[1:5], 10, [13:17]}) begin
      $display("TEST FAIL: 11 inside {[1:5],10,[13:17]} should be false"); fails++;
    end

    // Negation
    x = 6;
    if (!(!(x inside {1, 2, 3}))) begin
      $display("TEST FAIL: !(6 inside {1,2,3}) should be true"); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
