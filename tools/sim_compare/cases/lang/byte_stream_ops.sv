// SIMCASE top=tb expect=pass
// Byte-granularity stream operator: {<< byte {struct}} packs/unpacks byte-at-a-time
typedef struct packed {
  logic [15:0] addr;
  logic [7:0]  cmd;
  logic [7:0]  len;
} Msg;

module tb;
  int fails = 0;
  initial begin
    automatic Msg m1;
    automatic Msg m2;
    automatic logic [3:0][7:0] bytes;  // 4 bytes packed

    m1.addr = 16'h1234;
    m1.cmd  = 8'h5A;
    m1.len  = 8'h03;

    // Pack struct into byte array (LSB-first streaming)
    bytes = {<< byte {m1}};

    // Unpack back
    m2 = {<< byte {bytes}};

    if (m2.addr !== m1.addr) begin
      $display("TEST FAIL: addr mismatch after byte stream: %04h vs %04h", m2.addr, m1.addr); fails++;
    end
    if (m2.cmd !== m1.cmd) begin
      $display("TEST FAIL: cmd mismatch: %02h vs %02h", m2.cmd, m1.cmd); fails++;
    end
    if (m2.len !== m1.len) begin
      $display("TEST FAIL: len mismatch: %02h vs %02h", m2.len, m1.len); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
