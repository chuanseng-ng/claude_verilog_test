// SIMCASE top=tb expect=pass
// Stream operator packing: pack a struct into a byte array and unpack it back
typedef struct packed {
  logic [15:0] addr;
  logic [7:0]  data;
  logic        valid;
  logic [6:0]  pad;
} Pkt;

module tb;
  int fails = 0;
  initial begin
    automatic Pkt p1;
    automatic Pkt p2;
    automatic logic [31:0] bits;

    p1.addr  = 16'hDEAD;
    p1.data  = 8'hBE;
    p1.valid = 1'b1;
    p1.pad   = 7'h00;

    // Pack struct into 32-bit vector via streaming
    bits = {<<{p1}};
    // Unpack back
    p2 = {<<{bits}};

    // After double reversal the fields must match
    if (p2.addr !== p1.addr) begin
      $display("TEST FAIL: addr mismatch: %04h vs %04h", p2.addr, p1.addr); fails++;
    end
    if (p2.data !== p1.data) begin
      $display("TEST FAIL: data mismatch: %02h vs %02h", p2.data, p1.data); fails++;
    end
    if (p2.valid !== p1.valid) begin
      $display("TEST FAIL: valid mismatch: %0b vs %0b", p2.valid, p1.valid); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
