// SIMCASE top=tb expect=pass
package types_pkg;
  typedef logic [3:0] nibble_t;
  typedef nibble_t [3:0] word_t;  // array of 4 nibbles = 16 bits
endpackage

module tb;
  import types_pkg::*;

  initial begin
    word_t w;
    w[0] = 4'hA;
    w[1] = 4'hB;
    w[2] = 4'hC;
    w[3] = 4'hD;
    if ($bits(w) !== 16) begin
      $display("TEST FAIL: $bits(word_t)=%0d != 16", $bits(w));
      $finish;
    end
    if (w[0] !== 4'hA || w[3] !== 4'hD) begin
      $display("TEST FAIL: element access w[0]=%0h w[3]=%0h", w[0], w[3]);
      $finish;
    end
    $display("TEST PASS");
  end
endmodule
