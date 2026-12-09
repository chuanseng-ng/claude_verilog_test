// SIMCASE top=tb expect=pass
// generate-if selecting between two implementations based on a parameter
module adder_impl #(parameter int FAST = 1)(
  output logic [15:0] sum,
  input  logic [7:0]  a,
  input  logic [7:0]  b
);
  generate
    if (FAST) begin : g_fast
      assign sum = {8'b0, a} + {8'b0, b};
    end else begin : g_slow
      always_comb sum = a + b;
    end
  endgenerate
endmodule

module tb;
  logic [7:0]  a, b;
  logic [15:0] sf, ss;
  adder_impl #(.FAST(1)) u_fast(.sum(sf), .a(a), .b(b));
  adder_impl #(.FAST(0)) u_slow(.sum(ss), .a(a), .b(b));

  initial begin
    a = 8'd100; b = 8'd55;
    #1;
    if (sf === 16'd155 && ss === 16'd155)
      $display("TEST PASS");
    else
      $display("TEST FAIL: fast=%0d slow=%0d", sf, ss);
    $finish;
  end
endmodule
