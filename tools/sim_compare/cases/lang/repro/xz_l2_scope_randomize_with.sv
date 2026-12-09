// SIMCASE top=tb timeout=30
// IEEE 1800-2017 18.12: scope randomize(var-list) with {...} on module variables (no std:: prefix).
module tb;
  bit [7:0] x; int ok;
  initial begin
    ok = randomize(x) with { x == 9; };
    if (ok != 1 || x != 9) $display("TEST FAIL: scope randomize ok=%0d x=%0d", ok, x);
    else begin
      ok = randomize(x);
      if (ok != 1) $display("TEST FAIL: scope randomize without with, ok=%0d", ok); else $display("TEST PASS");
    end
    $finish;
  end
endmodule
