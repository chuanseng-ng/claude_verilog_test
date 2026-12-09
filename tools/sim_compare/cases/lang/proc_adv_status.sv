// SIMCASE top=tb expect=pass
// process::status() returns RUNNING while running, FINISHED after.
// process::await() waits for the process to finish.
module tb;
  process child_p;
  process::state s_while_running;
  process::state s_after_finish;
  int child_done;

  task automatic run_child();
    child_p = process::self();
    #10;
    child_done = 1;
  endtask

  initial begin
    child_done = 0;
    fork
      run_child();
    join_none
    // small delay to let child start and register
    #1;
    if (child_p == null) begin
      $display("TEST FAIL: child_p handle is null");
      $finish;
    end
    s_while_running = child_p.status();
    // wait for child to finish
    child_p.await();
    s_after_finish = child_p.status();

    // After fork...join_none and #1, child is blocked on #10 → state is WAITING per IEEE 1800 §9.7.
    // RUNNING only holds while actively executing instructions (not blocked on events/delays).
    if (s_while_running !== process::WAITING) begin
      $display("TEST FAIL: status while running = %s, expected WAITING",
               s_while_running.name());
      $finish;
    end
    if (s_after_finish !== process::FINISHED) begin
      $display("TEST FAIL: status after finish = %s, expected FINISHED",
               s_after_finish.name());
      $finish;
    end
    if (!child_done) begin
      $display("TEST FAIL: child did not complete");
      $finish;
    end
    $display("TEST PASS");
  end
endmodule
