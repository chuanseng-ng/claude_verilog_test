// SIMCASE top=tb expect=pass
// wait(), event triggers, and ->trigger semantics
module tb;
  int fails = 0;
  event e1;
  event e2;
  int   shared_val = 0;

  initial begin
    #1;
    -> e1;        // trigger e1 after 1 time unit
  end

  initial begin
    @e1;          // wait for e1 trigger
    if (shared_val !== 0) begin
      $display("TEST FAIL: before e2, shared_val=%0d expected 0", shared_val); fails++;
    end
    shared_val = 42;
    -> e2;
  end

  initial begin
    @e2;          // wait for e2 trigger
    if (shared_val !== 42) begin
      $display("TEST FAIL: after e2, shared_val=%0d expected 42", shared_val); fails++;
    end

    // wait(cond): wait until condition becomes true
    begin
      automatic int v = 0;
      fork
        begin #3; v = 7; end
      join_none
      wait(v == 7);
      if (v !== 7) begin
        $display("TEST FAIL: wait(v==7): v=%0d", v); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
