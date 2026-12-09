// SIMCASE top=tb expect=pass
// Package typedef and enum, explicit and wildcard import
package color_pkg;
  typedef enum logic [1:0] {RED=0, GREEN=1, BLUE=2} color_t;
  typedef logic [7:0] byte_t;
  function automatic byte_t encode(color_t c);
    return {6'b0, c};
  endfunction
endpackage

import color_pkg::color_t;      // explicit import of typedef
import color_pkg::encode;       // explicit import of function

module tb;
  import color_pkg::byte_t;    // import inside module
  initial begin
    color_t c;
    byte_t  b;
    c = color_pkg::GREEN;
    b = encode(c);
    if (b === 8'h01)
      $display("TEST PASS");
    else
      $display("TEST FAIL: encode(GREEN)=%0h", b);
    $finish;
  end
endmodule
