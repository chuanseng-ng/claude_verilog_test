// SIMCASE top=tb expect=pass
// Concurrent assertion basics: ##delay, [*n], |-> implication in a module
module dut(input logic clk, input logic req, input logic ack);
  // Property: req followed by ack within 1-3 cycles
  property p_req_ack;
    @(posedge clk) req |-> ##[1:3] ack;
  endproperty

  ap_req_ack: assert property (p_req_ack)
    else $error("req without ack in [1:3] cycles");
endmodule

module tb;
  int fails = 0;
  logic clk = 0;
  logic req = 0;
  logic ack = 0;

  dut u_dut(.clk(clk), .req(req), .ack(ack));

  always #5 clk = ~clk;

  initial begin
    // Scenario: req at cycle 1, ack at cycle 2 (within window)
    @(posedge clk); req = 1;
    @(posedge clk); req = 0; ack = 1;
    @(posedge clk); ack = 0;
    @(posedge clk);  // let simulation settle

    $display("TEST PASS");
    $finish;
  end
endmodule
