// SIMCASE top=tb expect=pass
// Generate-for loop: 4 instances parameterized with i; verify hierarchy values
module param_cell #(parameter logic [31:0] IDX = 0) (output logic [31:0] val);
  assign val = IDX;
endmodule

module tb;
  logic [31:0] v[4];
  genvar gi;
  generate
    for (gi = 0; gi < 4; gi++) begin : gen
      param_cell #(.IDX(gi)) u (.val(v[gi]));
    end
  endgenerate

  initial begin
    #1;
    if (v[0] !== 32'd0 || v[1] !== 32'd1 || v[2] !== 32'd2 || v[3] !== 32'd3) begin
      $display("TEST FAIL: v=%0d %0d %0d %0d", v[0], v[1], v[2], v[3]);
      $finish;
    end
    $display("TEST PASS");
  end
endmodule
