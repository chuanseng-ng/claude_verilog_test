// SIMCASE top=tb expect=pass
// Two packages with the same identifier name; explicit qualification resolves conflict
package pkgA;
  parameter int VAL = 10;
endpackage

package pkgB;
  parameter int VAL = 20;
endpackage

module tb;
  initial begin
    int a, b;
    a = pkgA::VAL;
    b = pkgB::VAL;
    if (a === 10 && b === 20)
      $display("TEST PASS");
    else
      $display("TEST FAIL: a=%0d b=%0d", a, b);
    $finish;
  end
endmodule
