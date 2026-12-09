// SIMCASE top=tb expect=pass
package pkgA;
  typedef logic [7:0] byte_t;
endpackage

package pkgB;
  parameter int BW = 8;
endpackage

module tb;
  import pkgA::*;
  import pkgB::*;

  initial begin
    byte_t b = 8'hAB;
    if ($bits(b) !== BW) begin
      $display("TEST FAIL: $bits(byte_t)=%0d BW=%0d mismatch", $bits(b), BW);
      $finish;
    end
    if (b !== 8'hAB) begin $display("TEST FAIL: b value"); $finish; end
    $display("TEST PASS");
  end
endmodule
