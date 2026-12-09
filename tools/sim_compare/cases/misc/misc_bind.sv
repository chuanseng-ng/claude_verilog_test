// SIMCASE top=tb expect=pass
// bind directive: attach an assertion module to a DUT without modifying it
module dut(input logic [7:0] data, input logic valid, input logic clk);
  logic [7:0] reg_data;
  always_ff @(posedge clk) if (valid) reg_data <= data;
endmodule

module dut_assertions(input logic [7:0] data, input logic valid, input logic clk);
  int capture_count;
  initial capture_count = 0;
  always @(posedge clk) if (valid) capture_count++;
endmodule

bind dut dut_assertions u_assert(.data(data), .valid(valid), .clk(clk));

module tb;
  logic clk;
  logic [7:0] data;
  logic valid;
  dut u_dut(.data(data), .valid(valid), .clk(clk));

  initial clk = 0;
  always #5 clk = ~clk;

  initial begin
    data = 8'hAA; valid = 1'b0;
    @(posedge clk); #1; valid = 1'b1;
    @(posedge clk); #1; valid = 1'b1;
    @(posedge clk); #1; valid = 1'b0;
    @(posedge clk); #1;
    // the bound module saw 2 valid cycles
    if (u_dut.u_assert.capture_count === 2)
      $display("TEST PASS");
    else
      $display("TEST FAIL: capture_count=%0d", u_dut.u_assert.capture_count);
    $finish;
  end
endmodule
