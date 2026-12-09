// SIMCASE top=tb timeout=60
module tb;
  logic [3:0] a = 4'd3;
  initial begin
    #1 a = a + 4'd4;
    if (a === 4'd7) $display("TEST PASS"); else $display("TEST FAIL: a=%0d", a);
    $finish;
  end
endmodule
