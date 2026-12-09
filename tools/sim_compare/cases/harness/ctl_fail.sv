// SIMCASE top=tb timeout=60 expect=fail
module tb;
  initial begin
    #1 if (1 === 2) $display("TEST PASS"); else $display("TEST FAIL: deliberate");
    $finish;
  end
endmodule
