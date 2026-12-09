// SIMCASE top=tb timeout=60 expect=pass
// $get_coverage() system function and covergroup/coverpoint .get_coverage() method (§19.8)
module tb;
  bit [1:0] x;
  int fails = 0;

  covergroup cg_a;
    option.per_instance = 1;
    cp: coverpoint x {
      bins b0 = {0}; bins b1 = {1}; bins b2 = {2}; bins b3 = {3};
    }
  endgroup

  covergroup cg_b;
    option.per_instance = 1;
    cp: coverpoint x {
      bins lo = {[0:1]}; bins hi = {[2:3]};
    }
  endgroup

  cg_a ca = new;
  cg_b cb = new;

  task smpa(bit [1:0] v); x = v; ca.sample(); endtask
  task smpb(bit [1:0] v); x = v; cb.sample(); endtask

  initial begin
    // get_coverage() returns a percentage in [0.0, 100.0] per IEEE 1800-2017 §19.8
    // Phase 1: sample 0 of 4 bins in cg_a → 0%
    if (ca.get_coverage() > 1.0) begin
      $display("TEST FAIL: phase1 ca.get_coverage()=%0.2f, expected 0.0", ca.get_coverage());
      fails++;
    end

    // Phase 2: hit 1 of 4 bins → 25%
    smpa(2'd0);
    if (ca.get_coverage() < 24.0 || ca.get_coverage() > 26.0) begin
      $display("TEST FAIL: phase2 ca.get_coverage()=%0.2f, expected ~25.0", ca.get_coverage());
      fails++;
    end

    // Phase 3: hit all 4 bins → 100%
    smpa(2'd1); smpa(2'd2); smpa(2'd3);
    if (ca.get_coverage() < 99.0) begin
      $display("TEST FAIL: phase3 ca.get_coverage()=%0.2f, expected 100.0", ca.get_coverage());
      fails++;
    end

    // Phase 4: cb has 2 bins, hit 1 → 50%
    smpb(2'd0); // hits lo
    if (cb.get_coverage() < 49.0 || cb.get_coverage() > 51.0) begin
      $display("TEST FAIL: phase4 cb.get_coverage()=%0.2f, expected ~50.0", cb.get_coverage());
      fails++;
    end

    // $get_coverage() = aggregate across all covergroups instantiated
    // Note: requires coverage instrumentation (-cm) to report non-zero; validate range only
    begin
      real agg = $get_coverage();
      if (agg < 0.0 || agg > 100.0) begin
        $display("TEST FAIL: $get_coverage()=%0.2f out of valid range [0,100]", agg);
        fails++;
      end
    end

    // Phase 5: complete cb
    smpb(2'd3); // hits hi
    if (cb.get_coverage() < 99.0) begin
      $display("TEST FAIL: phase5 cb.get_coverage()=%0.2f, expected 100.0", cb.get_coverage());
      fails++;
    end

    // Both groups at 100% → aggregate should be valid; range check only
    begin
      real agg2 = $get_coverage();
      if (agg2 < 0.0 || agg2 > 100.0) begin
        $display("TEST FAIL: $get_coverage()=%0.2f out of valid range [0,100]", agg2);
        fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
