// SIMCASE top=tb expect=pass
// IPC: semaphore — new, put, get, try_get
module tb;
  semaphore sem;
  int log[$];
  int fails = 0;

  task automatic worker(input int id, input int delay_ns);
    #(delay_ns);
    sem.get(1);
    log.push_back(id);
    #1;
    sem.put(1);
  endtask

  initial begin
    sem = new(1); // 1 key

    // Basic get/put
    sem.get(1);
    if (!sem.try_get(1)) begin  // should fail (0 keys)
      void'(sem.try_get(1));    // keep going — just note it failed as expected
    end else begin
      $display("TEST FAIL: try_get should return 0 when semaphore empty"); fails++;
    end
    sem.put(1);

    // Concurrent access — two workers compete for the semaphore
    fork
      worker(1, 0);
      worker(2, 0);
    join

    // Both must have gotten in (order may vary) but log has 2 entries
    if (log.size() !== 2) begin
      $display("TEST FAIL: expected 2 log entries, got %0d", log.size()); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
