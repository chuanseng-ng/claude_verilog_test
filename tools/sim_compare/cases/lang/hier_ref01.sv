// SIMCASE top=tb expect=pass
// Hierarchical references: accessing signals in sub-modules
module sub(input logic clk, input logic rst, output logic [7:0] data);
  logic [7:0] internal_reg;
  always_ff @(posedge clk)
    if (rst) internal_reg <= 8'h00;
    else     internal_reg <= internal_reg + 8'h01;
  assign data = internal_reg;
endmodule

module tb;
  int fails = 0;
  logic clk = 0;
  logic rst = 1;
  logic [7:0] out_data;

  sub u_sub(.clk(clk), .rst(rst), .data(out_data));

  always #5 clk = ~clk;

  initial begin
    // Reset for 2 cycles then de-assert at negedge to avoid race with always_ff
    @(posedge clk);
    @(posedge clk);
    @(negedge clk);  // deassert mid-cycle, not at posedge, to avoid scheduling race
    rst = 0;

    // Count up 2 cycles
    @(posedge clk);  // 1st count: reg becomes 1
    @(posedge clk);  // 2nd count: reg becomes 2
    // After 2 counting clocks, internal_reg should be 2
    #1;
    if (tb.u_sub.internal_reg !== 8'h02) begin
      $display("TEST FAIL: hierarchical ref expected 2, got %02h", tb.u_sub.internal_reg); fails++;
    end
    // Also via output port
    if (out_data !== 8'h02) begin
      $display("TEST FAIL: port out_data expected 2, got %02h", out_data); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
