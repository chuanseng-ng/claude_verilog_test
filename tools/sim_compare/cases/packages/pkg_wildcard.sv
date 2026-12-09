// SIMCASE top=tb expect=pass
// Wildcard package import and package-qualified access
package math_pkg;
  parameter int PI_INT = 3;
  typedef int signed_t;
  function automatic int abs_val(int x);
    return (x < 0) ? -x : x;
  endfunction
endpackage

import math_pkg::*;

module tb;
  initial begin
    signed_t v;
    int r;
    v = -5;
    r = abs_val(v);
    if (r === 5 && PI_INT === 3)
      $display("TEST PASS");
    else
      $display("TEST FAIL: abs=%0d pi=%0d", r, PI_INT);
    $finish;
  end
endmodule
