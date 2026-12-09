// SIMCASE top=tb timeout=30
// XZ-001: declaration initializer + always_ff write on the same variable.
// VCS: Error-[ICPD_INIT]; xrun: *E,MULAXX.  xezim: accepts silently.
module tb;
  logic clk = 0;
  logic [7:0] src = 8'hA5;           // initializer ...
  always #5 clk = ~clk;
  always_ff @(posedge clk) src <= src + 8'd1;  // ... and an always_ff driver
  initial begin
    repeat (3) @(posedge clk);
    #1 if (src === 8'hA8) $display("TEST PASS"); else $display("TEST FAIL: src=%0h", src);
    $finish;
  end
endmodule
