// SIMCASE top=tb expect=pass
package mathpkg;
  typedef logic signed [15:0] int16_t;
  parameter int MAX = 255;
  function automatic int clamp(int x);
    if (x < 0)   return 0;
    if (x > MAX) return MAX;
    return x;
  endfunction
endpackage

module tb;
  import mathpkg::int16_t;
  import mathpkg::MAX;
  import mathpkg::clamp;

  initial begin
    int16_t v = 16'sd42;
    int r;
    // typedef: 16-bit signed
    if ($bits(v) !== 16) begin $display("TEST FAIL: int16_t width %0d != 16", $bits(v)); $finish; end
    if (v !== 16'sd42)   begin $display("TEST FAIL: v value"); $finish; end
    // parameter
    if (MAX !== 255) begin $display("TEST FAIL: MAX=%0d != 255", MAX); $finish; end
    // function
    r = clamp(-5);  if (r !== 0)   begin $display("TEST FAIL: clamp(-5)=%0d", r); $finish; end
    r = clamp(100); if (r !== 100) begin $display("TEST FAIL: clamp(100)=%0d", r); $finish; end
    r = clamp(300); if (r !== 255) begin $display("TEST FAIL: clamp(300)=%0d", r); $finish; end
    $display("TEST PASS");
  end
endmodule
