// SIMCASE top=tb timeout=60 expect=pass
// A7 repro XZ-S6: IEEE 1800-2017 16.4 allows only a subroutine call as the action of a deferred immediate
// assertion. xrun rejects this file (ILLSTM); xezim 0.11.5 accepts and runs it.
module tb;
  int d0_p, d0_f, x;
  always @(x) assert #0 (x == 1) d0_p++; else d0_f++;   // illegal action statements
  initial begin
    #1 x = 1; #1 x = 2; #1;
    $display("CNT d0_p=%0d d0_f=%0d", d0_p, d0_f);
    $display("TEST PASS");
    $finish;
  end
endmodule
