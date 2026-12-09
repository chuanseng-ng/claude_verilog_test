// SIMCASE top=tb expect=pass
module tb;
  logic clk;
  logic [7:0] src_data;
  logic [7:0] sampled;

  clocking cb @(posedge clk);
    input  #1step sampled_in = src_data;
    output data_out = src_data;
  endclocking

  initial clk = 0;
  always #5 clk = ~clk;

  initial begin
    src_data = 8'hA5;
    @(posedge clk);
    #1;
    sampled = cb.sampled_in;
    if (sampled === 8'hA5)
      $display("TEST PASS");
    else
      $display("TEST FAIL: sampled=%0h expected=a5", sampled);
    $finish;
  end
endmodule
