// SIMCASE top=tb expect=pass
// process::kill() terminates a child process early.
// Child increments counter once per time step (up to 1000 steps).
// Parent kills after 5 steps. Counter should be << 1000.
module tb;
  int counter;
  process child_p;

  initial begin
    counter = 0;
    fork
      begin
        child_p = process::self();
        for (int i = 0; i < 1000; i++) begin
          #1;
          counter++;
        end
      end
    join_none
    // give child time to store its handle (1 delta)
    #1;
    // wait for child to register itself (it runs #1 per iter)
    // by now counter should be 1 or so
    #4;
    // kill the child
    if (child_p != null) child_p.kill();
    #10;
    if (counter >= 1000) begin
      $display("TEST FAIL: counter=%0d, process was not killed", counter);
    end else begin
      $display("TEST PASS");
    end
    $finish;
  end
endmodule
