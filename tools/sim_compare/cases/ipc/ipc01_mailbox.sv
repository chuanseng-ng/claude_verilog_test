// SIMCASE top=tb expect=pass
// IPC: mailbox — put/get, tryget, num(), peek
module tb;
  mailbox #(int) mb;
  int got;
  int fails = 0;

  initial begin
    mb = new(4); // bound = 4

    // put some items
    mb.put(10);
    mb.put(20);
    mb.put(30);

    if (mb.num() !== 3) begin
      $display("TEST FAIL: num() expected 3, got %0d", mb.num()); fails++;
    end

    // peek — does not remove
    mb.peek(got);
    if (got !== 10) begin
      $display("TEST FAIL: peek expected 10, got %0d", got); fails++;
    end
    if (mb.num() !== 3) begin
      $display("TEST FAIL: num() after peek expected 3, got %0d", mb.num()); fails++;
    end

    // get — removes
    mb.get(got);
    if (got !== 10) begin
      $display("TEST FAIL: get expected 10, got %0d", got); fails++;
    end
    if (mb.num() !== 2) begin
      $display("TEST FAIL: num() after get expected 2, got %0d", mb.num()); fails++;
    end

    // tryget — non-blocking
    if (!mb.try_get(got)) begin
      $display("TEST FAIL: try_get should succeed (mailbox non-empty)"); fails++;
    end
    if (got !== 20) begin
      $display("TEST FAIL: try_get expected 20, got %0d", got); fails++;
    end

    // empty mailbox: try_get should return 0
    mb.get(got); // drain last (30)
    if (mb.try_get(got)) begin
      $display("TEST FAIL: try_get on empty mailbox should return 0"); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
