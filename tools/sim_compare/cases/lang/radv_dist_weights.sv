// SIMCASE top=tb expect=pass
// dist constraint with weights: x dist {0 := 1, 1 := 9}
// 10% zeros, 90% ones expected. With n=1000 and p=0.1, mu=100, sigma≈9.5.
// Accept [50,200] (>5-sigma slack) so statistical flakiness is negligible.
class dist_c;
  rand int x;
  constraint c { x dist {0 := 1, 1 := 9}; }
endclass

module tb;
  dist_c obj;
  int zeros, ones, other;
  initial begin
    obj = new;
    zeros = 0; ones = 0; other = 0;
    for (int i = 0; i < 1000; i++) begin
      void'(obj.randomize());
      if      (obj.x == 0) zeros++;
      else if (obj.x == 1) ones++;
      else                  other++;
    end
    if (other > 0) begin
      $display("TEST FAIL: got x=%0d which is neither 0 nor 1", obj.x);
      $finish;
    end
    if (zeros < 50 || zeros > 200) begin
      $display("TEST FAIL: distribution check failed zeros=%0d (expected 50..200)", zeros);
      $finish;
    end
    $display("TEST PASS");
  end
endmodule
