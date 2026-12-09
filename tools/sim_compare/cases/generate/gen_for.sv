// SIMCASE top=tb expect=pass
// generate-for loop instantiating N identical adder modules
module adder #(parameter int BASE = 0)(output logic [7:0] out, input logic [7:0] in);
  assign out = in + 8'(BASE);
endmodule

module tb;
  localparam int N = 4;
  logic [7:0] ins  [N];
  logic [7:0] outs [N];
  genvar gi;
  generate
    for (gi = 0; gi < N; gi++) begin : g_add
      adder #(.BASE(gi)) u(.out(outs[gi]), .in(ins[gi]));
    end
  endgenerate

  int errs;
  initial begin
    errs = 0;
    for (int i = 0; i < N; i++) ins[i] = 8'(10 + i);
    #1;
    for (int i = 0; i < N; i++)
      if (outs[i] !== 8'(10 + i + i)) errs++;
    if (errs == 0) $display("TEST PASS");
    else           $display("TEST FAIL: %0d errors", errs);
    $finish;
  end
endmodule
