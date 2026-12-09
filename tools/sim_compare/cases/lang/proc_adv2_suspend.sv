// SIMCASE top=tb expect=pass
// process::state.name() — confirm enum method returns non-empty string.
// xezim bug #29: process::state.name() returns empty string "".
module tb;
  int fails = 0;

  initial begin
    // Test that process::state enum literals have non-empty .name() strings.
    // All 5 enum values (FINISHED, RUNNING, WAITING, SUSPENDED, KILLED) must return
    // a non-empty string from .name(). xezim bug #29: returns "" for all.
    begin
      automatic process::state st_f = process::FINISHED;
      automatic process::state st_r = process::RUNNING;
      automatic process::state st_w = process::WAITING;
      automatic process::state st_s = process::SUSPENDED;
      automatic process::state st_k = process::KILLED;

      if (st_f.name() == "") begin
        $display("TEST FAIL: FINISHED.name() is empty (xezim bug #29)"); fails++;
      end
      if (st_r.name() == "") begin
        $display("TEST FAIL: RUNNING.name() is empty (xezim bug #29)"); fails++;
      end
      if (st_w.name() == "") begin
        $display("TEST FAIL: WAITING.name() is empty (xezim bug #29)"); fails++;
      end
      if (st_s.name() == "") begin
        $display("TEST FAIL: SUSPENDED.name() is empty (xezim bug #29)"); fails++;
      end
      if (st_k.name() == "") begin
        $display("TEST FAIL: KILLED.name() is empty (xezim bug #29)"); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
