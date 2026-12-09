// SIMCASE top=tb expect=pass
// Patterned assignment for structs, arrays, and 'default:' pattern
typedef struct packed {
  int    id;
  logic  valid;
  logic [7:0] data;
} Rec;

typedef struct packed {
  Rec  r;
  int  seq;
} Frame;

module tb;
  int fails = 0;
  initial begin
    // Struct assignment pattern
    begin
      automatic Rec r = '{id: 42, valid: 1'b1, data: 8'hAB};
      if (r.id !== 42 || r.valid !== 1'b1 || r.data !== 8'hAB) begin
        $display("TEST FAIL: struct pattern: id=%0d valid=%b data=%02h", r.id, r.valid, r.data); fails++;
      end
    end

    // Default pattern
    begin
      automatic Rec r2 = '{default: '0};
      if (r2.id !== 0 || r2.valid !== 1'b0 || r2.data !== 8'h00) begin
        $display("TEST FAIL: struct default pattern failed"); fails++;
      end
    end

    // Array assignment pattern
    begin
      automatic int a[5] = '{1, 2, 3, 4, 5};
      if (a[0] !== 1 || a[4] !== 5) begin
        $display("TEST FAIL: array pattern: a[0]=%0d a[4]=%0d", a[0], a[4]); fails++;
      end
    end

    // Array with default
    begin
      automatic int b[4] = '{default: 7};
      if (b[0] !== 7 || b[3] !== 7) begin
        $display("TEST FAIL: array default pattern: b[0]=%0d b[3]=%0d", b[0], b[3]); fails++;
      end
    end

    // Nested struct (Frame typedef at module scope above)
    begin
      automatic Frame f = '{r: '{id: 5, valid: 1'b1, data: 8'hFF}, seq: 100};
      if (f.r.id !== 5 || f.seq !== 100) begin
        $display("TEST FAIL: nested struct: r.id=%0d seq=%0d", f.r.id, f.seq); fails++;
      end
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
