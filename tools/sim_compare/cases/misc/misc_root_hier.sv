// SIMCASE top=tb expect=pass
// Tests: $root hierarchical reference and $unit-scope function.
// $root gives absolute path to the top.

// $unit-scope function (defined outside any module)
function automatic int add_ten(int x);
  return x + 10;
endfunction

module dut;
  int counter = 55;
endmodule

module tb;
  dut u_dut();
  int fails = 0;

  initial begin
    // Hierarchical reference through $root
    if ($root.tb.u_dut.counter !== 55)
      begin $display("TEST FAIL: $root hier got %0d expected 55",
                     $root.tb.u_dut.counter); fails++; end

    // $unit-scope function call
    if (add_ten(5) !== 15)
      begin $display("TEST FAIL: add_ten(5)=%0d expected 15", add_ten(5)); fails++; end
    if (add_ten(-3) !== 7)
      begin $display("TEST FAIL: add_ten(-3)=%0d expected 7", add_ten(-3)); fails++; end

    if (fails == 0)
      $display("TEST PASS");
    $finish;
  end
endmodule
