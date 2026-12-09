// SIMCASE top=tb expect=pass
// SV checker construct: a named assertion container with its own variables
checker handshake_chk(logic req, logic ack, logic clk);
  logic pending;
  default clocking @(posedge clk); endclocking
  initial pending = 1'b0;
  always @(posedge clk) begin
    if (req && !ack)  pending <= 1'b1;
    if (ack)          pending <= 1'b0;
  end
  // just check it elaborates; not asserting formal properties here
endchecker

module tb;
  logic clk, req, ack;
  handshake_chk u_chk(req, ack, clk);

  initial clk = 0;
  always #5 clk = ~clk;

  initial begin
    req = 0; ack = 0;
    @(posedge clk); req = 1;
    @(posedge clk); ack = 1;
    @(posedge clk); req = 0; ack = 0;
    @(posedge clk); #1;
    $display("TEST PASS");
    $finish;
  end
endmodule
