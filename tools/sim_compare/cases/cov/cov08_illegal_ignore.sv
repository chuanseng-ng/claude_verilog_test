// SIMCASE top=tb timeout=60 expect=pass
// Illegal bins and ignore bins: ignore bins not counted, $get_coverage result (§19.5.1 / §19.8)
module tb;
  bit [2:0] v;
  int fails = 0;

  // Covergroup with explicit, ignore and illegal bins
  covergroup cg_ig;
    option.per_instance = 1;
    cp: coverpoint v {
      bins low  = {[0:1]};  // 2 values
      bins mid  = {[2:4]};  // 3 values
      // ignore bins: value 5 and 6 → not counted, not flagged
      ignore_bins ig56 = {5, 6};
      // illegal bins: value 7 → triggers error
      illegal_bins ill7 = {7};
    }
  endgroup

  cg_ig c = new;

  task smp(bit [2:0] val);
    v = val; c.sample();
  endtask

  initial begin
    // Hit both real bins
    smp(3'd0); // → low
    smp(3'd3); // → mid

    // Both bins covered: should be 100%
    if (c.get_inst_coverage() < 0.99) begin
      $display("TEST FAIL: 2 real bins hit, expected 100%% got %0.1f%%",
               c.get_inst_coverage() * 100.0);
      fails++;
    end

    // Hit ignore bin: must NOT change coverage
    smp(3'd5);
    if (c.get_inst_coverage() < 0.99) begin
      $display("TEST FAIL: ignore bin sample reduced coverage");
      fails++;
    end

    // Verify $get_coverage() is accessible and reasonable
    begin
      real g = $get_coverage();
      if (g < 0.0 || g > 100.0) begin
        $display("TEST FAIL: $get_coverage() = %0.2f out of [0,100]", g);
        fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
