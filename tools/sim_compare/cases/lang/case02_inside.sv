// SIMCASE top=tb expect=pass
// 'case inside' statement with don't-care wildcard matching
module tb;
  int fails = 0;

  function automatic string decode(input logic [3:0] x);
    case (x) inside
      4'b0000:           decode = "zero";
      4'b0001, 4'b0010: decode = "one_or_two";
      4'b0?1?:          decode = "pattern_0x1x";
      [4'h8:4'hF]:      decode = "high";
      default:          decode = "other";
    endcase
  endfunction

  initial begin
    if (decode(4'h0) != "zero") begin
      $display("TEST FAIL: 0 expected 'zero', got '%s'", decode(4'h0)); fails++;
    end
    if (decode(4'h1) != "one_or_two") begin
      $display("TEST FAIL: 1 expected 'one_or_two', got '%s'", decode(4'h1)); fails++;
    end
    if (decode(4'h2) != "one_or_two") begin
      $display("TEST FAIL: 2 expected 'one_or_two', got '%s'", decode(4'h2)); fails++;
    end
    if (decode(4'hA) != "high") begin
      $display("TEST FAIL: 0xA expected 'high', got '%s'", decode(4'hA)); fails++;
    end
    if (decode(4'hF) != "high") begin
      $display("TEST FAIL: 0xF expected 'high', got '%s'", decode(4'hF)); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
