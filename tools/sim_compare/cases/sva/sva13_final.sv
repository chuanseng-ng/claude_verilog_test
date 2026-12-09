// SIMCASE top=tb timeout=60 expect=pass
// A7 SVA case sva13_final: assert final (16.4.3) on a stable condition
module tb;
  int fin_p, fin_f, x;
  function void ip(); fin_p++; endfunction
  function void ifl(); fin_f++; endfunction
  always @(x) assert final (x >= 0) ip(); else ifl();
  initial begin
    x = 0; #1 x = 1; #1 x = -1; #1 x = 5; #5;
    $display("CNT fin_p=%0d", fin_p); $display("CNT fin_f=%0d", fin_f);
    $display("TEST PASS");
    $finish;
  end
endmodule
