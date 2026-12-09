// SIMCASE top=tb timeout=60 expect=pass
// A7 repro xz_s1_accept_on: accept_on/reject_on/sync_accept_on/sync_reject_on (16.12.14)
// xezim 0.11.5: parse error on the property operator below; IEEE 1800-2017 16.12 defines it.
module tb;
  bit clk = 0; always #5 clk = ~clk;
  bit a, b, c; int p, f;
  assert property (@(posedge clk) accept_on (c) (a |-> ##2 b)) p++; else f++;
  initial begin
    repeat (12) begin @(negedge clk); a = ~a; b = ~b; c = 0; end
    $display("CNT p=%0d f=%0d", p, f);
    $display("TEST PASS");
    $finish;
  end
endmodule
