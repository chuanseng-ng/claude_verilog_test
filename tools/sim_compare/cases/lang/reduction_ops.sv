// SIMCASE top=tb expect=pass
// Reduction operators: &, |, ^, ~&, ~|, ~^ (xnor) on vectors
module tb;
  int fails = 0;
  initial begin
    // AND reduction: &x — 1 iff all bits are 1
    if (&8'hFF !== 1'b1) begin
      $display("TEST FAIL: &0xFF expected 1, got %b", &8'hFF); fails++;
    end
    if (&8'hFE !== 1'b0) begin
      $display("TEST FAIL: &0xFE expected 0, got %b", &8'hFE); fails++;
    end

    // OR reduction: |x — 1 iff any bit is 1
    if (|8'h00 !== 1'b0) begin
      $display("TEST FAIL: |0x00 expected 0, got %b", |8'h00); fails++;
    end
    if (|8'h01 !== 1'b1) begin
      $display("TEST FAIL: |0x01 expected 1, got %b", |8'h01); fails++;
    end

    // XOR reduction: ^x — parity (1 if odd number of 1s)
    if (^8'b0101_0101 !== 1'b0) begin  // 4 ones = even
      $display("TEST FAIL: ^0x55 expected 0 (even parity), got %b", ^8'b0101_0101); fails++;
    end
    if (^8'b0101_0100 !== 1'b1) begin  // 3 ones = odd
      $display("TEST FAIL: ^3-ones expected 1 (odd parity), got %b", ^8'b0101_0100); fails++;
    end

    // NAND reduction: ~&
    if (~&8'hFF !== 1'b0) begin
      $display("TEST FAIL: ~&0xFF expected 0, got %b", ~&8'hFF); fails++;
    end
    if (~&8'hFE !== 1'b1) begin
      $display("TEST FAIL: ~&0xFE expected 1, got %b", ~&8'hFE); fails++;
    end

    // NOR reduction: ~|
    if (~|8'h00 !== 1'b1) begin
      $display("TEST FAIL: ~|0x00 expected 1, got %b", ~|8'h00); fails++;
    end

    // XNOR reduction: ~^
    if (~^8'b0101_0101 !== 1'b1) begin  // even parity -> ~^ = 1
      $display("TEST FAIL: ~^0x55 expected 1, got %b", ~^8'b0101_0101); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
