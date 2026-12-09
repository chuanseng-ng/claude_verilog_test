// SIMCASE top=tb expect=pass
// Covergroup with bins and get_coverage — explicit sample() style
module tb;
  int fails = 0;

  // Covergroup with explicit sample function (no clock)
  covergroup cg with function sample(int v);
    cp_low:  coverpoint v {
      bins low_vals = {[0:9]};
      bins hi_vals  = {[10:19]};
    }
    cp_parity: coverpoint v[0] {   // LSB parity
      bins even_v = {0};
      bins odd_v  = {1};
    }
  endgroup

  cg cg_inst = new();

  initial begin
    // Sample with values hitting each bin
    cg_inst.sample(5);    // low_vals, odd
    cg_inst.sample(4);    // low_vals, even
    cg_inst.sample(15);   // hi_vals, odd
    cg_inst.sample(10);   // hi_vals, even

    begin
      automatic real cov = cg_inst.get_coverage();
      if (cov < 99.0) begin
        $display("TEST FAIL: get_coverage() expected ~100.0, got %f", cov); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
