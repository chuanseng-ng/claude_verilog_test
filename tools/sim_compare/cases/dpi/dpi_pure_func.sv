// SIMCASE top=tb expect=pass
// 'pure' and 'context' DPI import qualifiers — elaboration test.
import "DPI-C" pure    function int pure_add(int a, int b);
import "DPI-C" context task   ctx_wait(int ms);

module tb;
  initial begin
    $display("TEST PASS");
    $finish;
  end
endmodule
