// SIMCASE top=tb expect=pass
// Generate loop wires up 4 adder instances; check all results.
module adder (
  input  logic [7:0] a,
  input  logic [7:0] b,
  output logic [7:0] sum
);
  assign sum = a + b;
endmodule

module tb;
  logic [7:0] a_in[4]  = '{8'd1, 8'd10, 8'd100, 8'd200};
  logic [7:0] b_in[4]  = '{8'd2, 8'd20, 8'd55,  8'd50};
  logic [7:0] result[4];
  genvar gi;
  generate
    for (gi = 0; gi < 4; gi++) begin : gen_add
      adder u_add (.a(a_in[gi]), .b(b_in[gi]), .sum(result[gi]));
    end
  endgenerate

  initial begin
    #1;
    if (result[0] !== 8'd3)   begin $display("TEST FAIL: [0]=%0d", result[0]); $finish; end
    if (result[1] !== 8'd30)  begin $display("TEST FAIL: [1]=%0d", result[1]); $finish; end
    if (result[2] !== 8'd155) begin $display("TEST FAIL: [2]=%0d", result[2]); $finish; end
    if (result[3] !== 8'd250) begin $display("TEST FAIL: [3]=%0d", result[3]); $finish; end
    $display("TEST PASS");
  end
endmodule
