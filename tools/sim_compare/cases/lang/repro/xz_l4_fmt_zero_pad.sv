// SIMCASE top=tb timeout=30
// '%05d' zero-pad flag. Not defined by IEEE 1800-2017 21.2.1 (only %0d minimal width), but accepted by VCS and xrun.
module tb;
  string s;
  initial begin
    s = $sformatf("%05d|%04h|%08b", 5, 8'h0A, 4'b101);
    if (s == "00005|000a|00000101") $display("TEST PASS"); else $display("TEST FAIL: got [%s]", s);
    $finish;
  end
endmodule
