// SIMCASE top=tb timeout=60
// semaphore get/put/try_get (key counts), mutual exclusion, event trigger/wait/@, ->> nonblocking, wait(ev.triggered), event handle assignment, merged events.
module tb;
  int fails = 0;
  semaphore sem = new(2);
  semaphore mtx = new(1);
  int inside_cnt, max_inside;
  event e1, e2, e3;
  event alias_e;
  int got;
  bit [3:0] woke;
  task automatic worker();
    mtx.get(1);
    inside_cnt++; if (inside_cnt > max_inside) max_inside = inside_cnt;
    #2;
    inside_cnt--;
    mtx.put(1);
  endtask
  initial begin
    if (!sem.try_get(1)) begin fails++; $display("chk line %0d", `__LINE__); end
    if (!sem.try_get(1)) begin fails++; $display("chk line %0d", `__LINE__); end
    if (sem.try_get(1)) begin fails++; $display("try_get with no keys succeeded"); end
    sem.put(2);
    if (!sem.try_get(2)) begin fails++; $display("try_get(2) after put(2)"); end
    sem.put(2);
    fork worker(); worker(); worker(); join
    if (max_inside != 1) begin fails++; $display("mutual exclusion violated, max=%0d", max_inside); end
    // events
    alias_e = e3;
    fork
      begin @e1; woke[0] = 1; end
      begin wait (e2.triggered); woke[1] = 1; end
      begin @alias_e; woke[2] = 1; end
    join_none
    #1; ->e1; ->e2; #1; ->e3; #1;
    if (woke !== 4'b0111) begin fails++; $display("woke=%b", woke); end
    // triggered stays set for the whole time step; wait after trigger in same step succeeds
    #5; ->e1; if (!e1.triggered) begin fails++; $display("triggered not set in the same step"); end
    #1; if (e1.triggered) begin fails++; $display("triggered persisted into next step"); end
    // ->> nonblocking trigger fires in NBA region of the current step
    got = 0;
    fork begin @e2; got = 1; end join_none
    #1; ->>e2; #1;
    if (got != 1) begin fails++; $display("->> not seen"); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
