// SIMCASE top=tb expect=pass
// Packed union: access same bits as different types
typedef struct packed {
  logic [15:0] hi;
  logic [15:0] lo;
} HalfWords;

typedef union packed {
  logic [31:0] dword;
  HalfWords    halves;
  logic [3:0][7:0] bytes;
} Word;

module tb;
  int fails = 0;
  initial begin
    automatic Word w;

    // Set via dword member
    w.dword = 32'hDEAD_BEEF;

    // Read via halves
    if (w.halves.hi !== 16'hDEAD) begin
      $display("TEST FAIL: halves.hi expected 0xDEAD, got %04h", w.halves.hi); fails++;
    end
    if (w.halves.lo !== 16'hBEEF) begin
      $display("TEST FAIL: halves.lo expected 0xBEEF, got %04h", w.halves.lo); fails++;
    end

    // Read via bytes (packed array: [3] is MSB, [0] is LSB for big-endian bit layout)
    if (w.bytes[3] !== 8'hDE) begin
      $display("TEST FAIL: bytes[3] expected 0xDE, got %02h", w.bytes[3]); fails++;
    end
    if (w.bytes[0] !== 8'hEF) begin
      $display("TEST FAIL: bytes[0] expected 0xEF, got %02h", w.bytes[0]); fails++;
    end

    // Modify via bytes and read back via dword
    w.bytes[1] = 8'hFF;  // change second-lowest byte
    if (w.dword[15:8] !== 8'hFF) begin
      $display("TEST FAIL: after bytes[1]=FF, dword[15:8] expected 0xFF, got %02h", w.dword[15:8]); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
