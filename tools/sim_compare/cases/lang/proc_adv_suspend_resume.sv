// SIMCASE top=tb expect=pass
// process::suspend() and process::resume().
// Child increments counter every timestep.
// Parent: suspend → wait 5 steps → verify counter frozen → resume → wait → verify runs again.
module tb;
  int counter;
  process child_p;
  int counter_at_suspend;

  initial begin
    counter = 0;
    fork
      begin
        child_p = process::self();
        forever begin
          #1;
          counter++;
        end
      end
    join_none
    // let child start
    #2;
    // suspend
    if (child_p != null) child_p.suspend();
    counter_at_suspend = counter;
    #5;
    // counter should not have changed
    if (counter !== counter_at_suspend) begin
      $display("TEST FAIL: counter changed during suspend: was %0d now %0d",
               counter_at_suspend, counter);
      $finish;
    end
    // resume
    if (child_p != null) child_p.resume();
    #5;
    // counter should have advanced
    if (counter <= counter_at_suspend) begin
      $display("TEST FAIL: counter did not advance after resume: %0d", counter);
      $finish;
    end
    if (child_p != null) child_p.kill();
    $display("TEST PASS");
    $finish;
  end
endmodule
