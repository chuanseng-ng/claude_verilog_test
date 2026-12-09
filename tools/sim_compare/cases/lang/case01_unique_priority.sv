// SIMCASE top=tb expect=pass
// unique case and priority case semantics
module tb;
  int fails = 0;

  function automatic int decode_unique(input int x);
    unique case (x)
      1: decode_unique = 100;
      2: decode_unique = 200;
      3: decode_unique = 300;
      default: decode_unique = -1;
    endcase
  endfunction

  function automatic int decode_priority(input int x);
    priority case (1'b1)
      (x > 10): decode_priority = 3;
      (x > 5):  decode_priority = 2;
      (x > 0):  decode_priority = 1;
      default:  decode_priority = 0;
    endcase
  endfunction

  initial begin
    // unique case: each value maps to exactly one arm
    if (decode_unique(1) !== 100) begin
      $display("TEST FAIL: unique case 1 expected 100, got %0d", decode_unique(1)); fails++;
    end
    if (decode_unique(3) !== 300) begin
      $display("TEST FAIL: unique case 3 expected 300, got %0d", decode_unique(3)); fails++;
    end
    if (decode_unique(9) !== -1) begin
      $display("TEST FAIL: unique case 9 expected -1, got %0d", decode_unique(9)); fails++;
    end

    // priority case: first matching condition wins
    if (decode_priority(15) !== 3) begin
      $display("TEST FAIL: priority case 15 expected 3, got %0d", decode_priority(15)); fails++;
    end
    if (decode_priority(7) !== 2) begin
      $display("TEST FAIL: priority case 7 expected 2, got %0d", decode_priority(7)); fails++;
    end
    if (decode_priority(3) !== 1) begin
      $display("TEST FAIL: priority case 3 expected 1, got %0d", decode_priority(3)); fails++;
    end
    if (decode_priority(0) !== 0) begin
      $display("TEST FAIL: priority case 0 expected 0, got %0d", decode_priority(0)); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
