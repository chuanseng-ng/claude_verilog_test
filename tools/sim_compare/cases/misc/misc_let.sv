// SIMCASE top=tb expect=pass
// Tests: 'let' expressions (IEEE 1800 §11.12.1)
// let with arguments and let with no arguments (compile-time constant).

module tb;
  // let with one argument
  let is_set(logic v) = (v === 1'b1);

  // let with no arguments — constant expression
  let MAX_VAL = 8'hFF;

  logic a = 1'b1, b = 1'b0;
  int   fails = 0;

  initial begin
    // in if-conditions
    if (!is_set(a)) begin $display("TEST FAIL: is_set(1) should be true"); fails++; end
    if ( is_set(b)) begin $display("TEST FAIL: is_set(0) should be false"); fails++; end

    // as an expression value
    if (is_set(1'bz)) begin $display("TEST FAIL: is_set(z) should be false"); fails++; end
    if (is_set(1'bx)) begin $display("TEST FAIL: is_set(x) should be false"); fails++; end

    // argument-free let
    if (MAX_VAL !== 8'hFF) begin $display("TEST FAIL: MAX_VAL wrong"); fails++; end

    if (fails == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule
