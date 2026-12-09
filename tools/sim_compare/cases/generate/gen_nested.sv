// SIMCASE top=tb expect=pass
// Nested generate loops: 2x2 instances, each parameterized with (i*10 + j).
module idx_item #(parameter logic [31:0] VAL = 0) (output logic [31:0] out);
  assign out = VAL;
endmodule

module tb;
  logic [31:0] v[2][2];
  genvar gi, gj;
  generate
    for (gi = 0; gi < 2; gi++) begin : gen_i
      for (gj = 0; gj < 2; gj++) begin : gen_j
        idx_item #(.VAL(gi * 10 + gj)) u (.out(v[gi][gj]));
      end
    end
  endgenerate

  initial begin
    #1;
    // gen_i[1].gen_j[0].u.out should be 10
    if (v[0][0] !== 32'd0)  begin $display("TEST FAIL: [0][0]=%0d", v[0][0]); $finish; end
    if (v[0][1] !== 32'd1)  begin $display("TEST FAIL: [0][1]=%0d", v[0][1]); $finish; end
    if (v[1][0] !== 32'd10) begin $display("TEST FAIL: [1][0]=%0d", v[1][0]); $finish; end
    if (v[1][1] !== 32'd11) begin $display("TEST FAIL: [1][1]=%0d", v[1][1]); $finish; end
    $display("TEST PASS");
  end
endmodule
