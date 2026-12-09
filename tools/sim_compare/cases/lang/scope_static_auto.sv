// SIMCASE top=tb expect=pass
// Static vs automatic variable scoping in tasks and functions
module tb;
  int fails = 0;

  // Static task: local variable retains value across calls
  task static_counter(output int val);
    static int cnt = 0;
    cnt++;
    val = cnt;
  endtask

  // Automatic function: local variable is fresh each call
  function automatic int auto_counter();
    int cnt = 0;  // fresh each invocation
    cnt++;
    auto_counter = cnt;
  endfunction

  // Automatic function with passed-in accumulator
  function automatic int accumulate(input int prev, input int delta);
    accumulate = prev + delta;
  endfunction

  initial begin
    automatic int v1, v2, v3;

    // Static counter: persists between calls
    static_counter(v1);
    static_counter(v2);
    static_counter(v3);
    if (v1 !== 1 || v2 !== 2 || v3 !== 3) begin
      $display("TEST FAIL: static_counter expected 1,2,3 got %0d,%0d,%0d", v1, v2, v3); fails++;
    end

    // Automatic counter: always starts at 0
    if (auto_counter() !== 1 || auto_counter() !== 1) begin
      $display("TEST FAIL: auto_counter should always return 1"); fails++;
    end

    // Accumulate (pure function)
    begin
      automatic int acc = 0;
      for (int i = 1; i <= 5; i++) acc = accumulate(acc, i);
      if (acc !== 15) begin
        $display("TEST FAIL: accumulate 1..5 expected 15, got %0d", acc); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
