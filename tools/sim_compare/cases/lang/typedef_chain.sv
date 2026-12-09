// SIMCASE top=tb expect=pass
// Typedef chains, type aliases, and function pointer typedefs
typedef int              my_int_t;
typedef my_int_t         my_int2_t;
typedef logic [7:0]      byte_t;
typedef byte_t [3:0]     word32_t;    // array of 4 bytes
typedef string           str_t;

module tb;
  int fails = 0;
  initial begin
    automatic my_int2_t v = 42;
    automatic word32_t  w;
    automatic str_t     s = "hello";

    // Typedef chain resolves to base type
    if (v !== 42) begin
      $display("TEST FAIL: my_int2_t value expected 42, got %0d", v); fails++;
    end

    // Array typedef assignment
    w[0] = 8'hAA;
    w[1] = 8'hBB;
    w[2] = 8'hCC;
    w[3] = 8'hDD;
    if (w[2] !== 8'hCC) begin
      $display("TEST FAIL: word32_t[2] expected 0xCC, got %02h", w[2]); fails++;
    end

    // String typedef
    if (s != "hello") begin
      $display("TEST FAIL: str_t expected 'hello', got '%s'", s); fails++;
    end

    // Cast through typedef chain
    begin
      automatic my_int2_t x = my_int2_t'(3.14);  // real->int truncates
      if (x !== 3) begin
        $display("TEST FAIL: my_int2_t'(3.14) expected 3, got %0d", x); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
