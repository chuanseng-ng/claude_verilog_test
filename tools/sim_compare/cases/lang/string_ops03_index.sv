// SIMCASE top=tb expect=pass
// String index access with array-like bracket notation
// In SV, string[i] = char access; string[i:j] = substring (some tools)
module tb;
  int fails = 0;
  initial begin
    automatic string s = "Hello";

    // .getc() for indexed access (standard method)
    if (s.getc(0) !== 72) begin  // 'H' = 72
      $display("TEST FAIL: s.getc(0) expected 72, got %0d", s.getc(0)); fails++;
    end
    if (s.getc(4) !== 111) begin  // 'o' = 111
      $display("TEST FAIL: s.getc(4) expected 111 ('o'), got %0d", s.getc(4)); fails++;
    end

    // putc() modification
    begin
      automatic string t = "World";
      t.putc(0, "w");   // 'W' -> 'w' (lowercase)
      if (t != "world") begin
        $display("TEST FAIL: putc(0,'w') expected 'world', got '%s'", t); fails++;
      end
    end

    // substr to get individual characters
    begin
      automatic string second = s.substr(1, 1);  // "e"
      if (second != "e") begin
        $display("TEST FAIL: substr(1,1) expected 'e', got '%s'", second); fails++;
      end
    end

    // atoi / atohex
    begin
      automatic string num = "12345";
      automatic int v = num.atoi();
      if (v !== 12345) begin
        $display("TEST FAIL: '12345'.atoi() expected 12345, got %0d", v); fails++;
      end
    end
    begin
      automatic string hex = "BEEF";
      automatic int h = hex.atohex();
      if (h !== 32'hBEEF) begin
        $display("TEST FAIL: 'BEEF'.atohex() expected 0xBEEF, got %0h", h); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
