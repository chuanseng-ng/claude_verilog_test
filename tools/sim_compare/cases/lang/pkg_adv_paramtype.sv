// SIMCASE top=tb expect=pass
// Package with type parameter (SV LRM §26.2.4 package parameters)
// and package-scoped typedef/function

package math_pkg;
  parameter int BITS = 32;
  typedef logic [BITS-1:0] word_t;

  function automatic word_t add_words(word_t a, word_t b);
    add_words = a + b;
  endfunction

  function automatic word_t max_word(word_t a, word_t b);
    max_word = (a > b) ? a : b;
  endfunction
endpackage

module tb;
  import math_pkg::*;
  int fails = 0;

  initial begin
    automatic word_t x = 32'hABCD;
    automatic word_t y = 32'h1234;
    automatic word_t sum_r, max_r;

    sum_r = add_words(x, y);
    if (sum_r !== 32'hBE01) begin
      $display("TEST FAIL: add_words expected 0xBE01, got %08h", sum_r); fails++;
    end

    max_r = max_word(x, y);
    if (max_r !== 32'hABCD) begin
      $display("TEST FAIL: max_word expected 0xABCD, got %08h", max_r); fails++;
    end

    max_r = max_word(32'h0001, 32'hFFFF);
    if (max_r !== 32'hFFFF) begin
      $display("TEST FAIL: max_word(1,FFFF) expected 0xFFFF, got %08h", max_r); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
