// SIMCASE top=tb expect=pass
// String operations: substr, search, compare, format
module tb;
  int fails = 0;
  initial begin
    automatic string s = "Hello, World!";
    automatic string sub;

    // .len()
    if (s.len() !== 13) begin
      $display("TEST FAIL: len expected 13, got %0d", s.len()); fails++;
    end

    // .substr(start, end) — end is inclusive
    sub = s.substr(7, 11);
    if (sub != "World") begin
      $display("TEST FAIL: substr(7,11) expected 'World', got '%s'", sub); fails++;
    end

    sub = s.substr(0, 4);
    if (sub != "Hello") begin
      $display("TEST FAIL: substr(0,4) expected 'Hello', got '%s'", sub); fails++;
    end

    // .getc(index) — returns byte
    begin
      automatic byte c = s.getc(0);
      if (c !== 72) begin  // 'H' = 72
        $display("TEST FAIL: getc(0) expected 72 ('H'), got %0d", c); fails++;
      end
    end

    // .toupper() / .tolower()
    begin
      automatic string src_lo = "hello";
      automatic string upper = src_lo.toupper();
      if (upper != "HELLO") begin
        $display("TEST FAIL: toupper expected 'HELLO', got '%s'", upper); fails++;
      end
    end
    begin
      automatic string src_hi = "WORLD";
      automatic string lower = src_hi.tolower();
      if (lower != "world") begin
        $display("TEST FAIL: tolower expected 'world', got '%s'", lower); fails++;
      end
    end

    // String comparison (lexicographic via ==, !=, <, >)
    if (!("abc" < "abd")) begin
      $display("TEST FAIL: 'abc' < 'abd' should be true"); fails++;
    end
    if ("abc" == "abc" !== 1) begin
      $display("TEST FAIL: 'abc' == 'abc' should be 1"); fails++;
    end

    // Concatenation
    begin
      automatic string cat = {"foo", "bar"};
      if (cat != "foobar") begin
        $display("TEST FAIL: concat expected 'foobar', got '%s'", cat); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
