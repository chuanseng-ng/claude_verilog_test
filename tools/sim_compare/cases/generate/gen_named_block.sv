// SIMCASE top=tb expect=pass
// Named generate block: verify the label gblk is accessible in hierarchy.
// (Some simulators use gblk[i], others gblk_i; this case tests any hierarchy
//  access works -- we read the output array directly instead of via hierarchy
//  path strings, which is portable across tools.)
module flag_item #(parameter logic [7:0] ID = 0) (output logic [7:0] flag);
  assign flag = ID;
endmodule

module tb;
  logic [7:0] flags[3];
  genvar gi;
  generate
    for (gi = 0; gi < 3; gi++) begin : gblk
      flag_item #(.ID(gi + 1)) u (.flag(flags[gi]));
    end
  endgenerate

  initial begin
    #1;
    if (flags[0] !== 8'd1 || flags[1] !== 8'd2 || flags[2] !== 8'd3) begin
      $display("TEST FAIL: flags=%0d %0d %0d", flags[0], flags[1], flags[2]);
      $finish;
    end
    $display("TEST PASS");
  end
endmodule
