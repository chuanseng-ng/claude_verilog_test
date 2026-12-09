// SIMCASE top=tb expect=pass
// fork..join, fork..join_any, fork..join_none with disable fork and wait
module tb;
  int fails = 0;
  initial begin
    // fork..join: waits for all branches
    begin
      automatic int r1 = 0, r2 = 0;
      fork
        begin #5; r1 = 1; end
        begin #10; r2 = 2; end
      join
      if (r1 !== 1 || r2 !== 2) begin
        $display("TEST FAIL: fork..join: r1=%0d r2=%0d expected 1,2", r1, r2); fails++;
      end
    end

    // fork..join_any: returns when first branch completes
    begin
      automatic int fa = 0, fb = 0;
      fork
        begin #2; fa = 10; end
        begin #20; fb = 20; end
      join_any
      disable fork;  // kill remaining threads
      if (fa !== 10) begin
        $display("TEST FAIL: fork..join_any: fa=%0d expected 10", fa); fails++;
      end
      // fb may or may not be set — not testing
    end

    // fork..join_none: spawns and continues immediately
    begin
      automatic int fn = 0;
      fork
        begin #1; fn = 99; end
      join_none
      if (fn !== 0) begin
        $display("TEST FAIL: fork..join_none: fn should still be 0 at this point"); fails++;
      end
      #2;  // now let it complete
      if (fn !== 99) begin
        $display("TEST FAIL: fork..join_none: fn=%0d expected 99 after delay", fn); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
