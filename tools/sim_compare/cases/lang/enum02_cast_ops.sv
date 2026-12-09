// SIMCASE top=tb expect=pass
// Enum operations: $cast, .first/.last/.next/.prev, .num, .name
typedef enum int {
  RED   = 0,
  GREEN = 1,
  BLUE  = 2
} Color;

module tb;
  int fails = 0;
  initial begin
    automatic Color c;
    automatic Color c2;

    // $cast int->enum
    if (!$cast(c, 1)) begin
      $display("TEST FAIL: $cast(c, 1) returned 0"); fails++;
    end
    if (c !== GREEN) begin
      $display("TEST FAIL: $cast(c,1) expected GREEN, got %s", c.name()); fails++;
    end

    // .name()
    c = BLUE;
    if (c.name() != "BLUE") begin
      $display("TEST FAIL: BLUE.name() expected 'BLUE', got '%s'", c.name()); fails++;
    end

    // .num()
    if (c.num() !== 3) begin
      $display("TEST FAIL: .num() expected 3, got %0d", c.num()); fails++;
    end

    // .first() and .last()
    if (c.first() !== RED) begin
      $display("TEST FAIL: .first() expected RED, got %s", c.first().name()); fails++;
    end
    if (c.last() !== BLUE) begin
      $display("TEST FAIL: .last() expected BLUE, got %s", c.last().name()); fails++;
    end

    // .next() and .prev()
    c = GREEN;
    c2 = c.next();
    if (c2 !== BLUE) begin
      $display("TEST FAIL: GREEN.next() expected BLUE, got %s", c2.name()); fails++;
    end
    c2 = c.prev();
    if (c2 !== RED) begin
      $display("TEST FAIL: GREEN.prev() expected RED, got %s", c2.name()); fails++;
    end

    // Case with enum covers all values
    begin
      automatic int sum = 0;
      for (int i = 0; i < 3; i++) begin
        automatic Color col;
        if ($cast(col, i)) sum += int'(col);
      end
      if (sum !== 3) begin  // 0+1+2
        $display("TEST FAIL: enum loop sum expected 3, got %0d", sum); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
