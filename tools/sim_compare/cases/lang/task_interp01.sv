// SIMCASE top=tb expect=pass
// Tasks with output/inout arguments and time-consuming tasks
module tb;
  int fails = 0;

  // Task with output
  task automatic compute(input int a, input int b, output int result, output int remainder);
    result    = a / b;
    remainder = a % b;
  endtask

  // Time-consuming task (uses #delay)
  task automatic delayed_set(input int delay_ns, output int flag);
    #(delay_ns);
    flag = 1;
  endtask

  // Task called concurrently via fork
  task automatic parallel_work(input int id, output int done_id);
    #(id * 2);
    done_id = id;
  endtask

  initial begin
    automatic int q, r;
    automatic int flag;
    automatic int d1, d2, d3;

    // Output args
    compute(17, 5, q, r);
    if (q !== 3 || r !== 2) begin
      $display("TEST FAIL: compute(17,5) expected q=3 r=2, got q=%0d r=%0d", q, r); fails++;
    end

    // Time-consuming task with output
    flag = 0;
    delayed_set(5, flag);
    if (flag !== 1) begin
      $display("TEST FAIL: delayed_set: flag should be 1"); fails++;
    end

    // Parallel fork with tasks
    d1 = -1; d2 = -1; d3 = -1;
    fork
      parallel_work(1, d1);
      parallel_work(2, d2);
      parallel_work(3, d3);
    join
    if (d1 !== 1 || d2 !== 2 || d3 !== 3) begin
      $display("TEST FAIL: parallel tasks: d1=%0d d2=%0d d3=%0d", d1, d2, d3); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
