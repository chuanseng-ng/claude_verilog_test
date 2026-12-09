// SIMCASE top=tb timeout=30
// disable <block label> from inside a nested forever loop of that block terminates the block; execution resumes after its end (IEEE 1800-2017 9.6.2).
module tb;
  int fails = 0; int hits;
  initial begin
    begin : lbl
      forever begin hits++; if (hits == 5) disable lbl; #1; end
    end
    if (hits != 5 || $time != 4) begin fails++; $display("hits=%0d t=%0t", hits, $time); end
    if (fails == 0) $display("TEST PASS"); else $display("TEST FAIL: %0d", fails);
    $finish;
  end
endmodule
