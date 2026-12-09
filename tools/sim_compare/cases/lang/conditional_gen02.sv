// SIMCASE top=tb expect=pass
// Generate with parameter-based conditional: if/case generate
module adder #(parameter int WIDTH = 8, parameter bit CARRY_OUT = 0) (
  input  logic [WIDTH-1:0] a, b,
  output logic [WIDTH-1:0] sum,
  output logic             cout
);
  if (CARRY_OUT) begin : gen_carry
    logic [WIDTH:0] tmp;
    assign tmp = {1'b0, a} + {1'b0, b};
    assign sum  = tmp[WIDTH-1:0];
    assign cout = tmp[WIDTH];
  end else begin : gen_no_carry
    assign sum  = a + b;
    assign cout = 1'b0;
  end
endmodule

module tb;
  int fails = 0;
  logic [7:0] a, b, sum_nc, sum_c;
  logic       cout_nc, cout_c;

  adder #(.WIDTH(8), .CARRY_OUT(0)) u_nc(.a(a), .b(b), .sum(sum_nc), .cout(cout_nc));
  adder #(.WIDTH(8), .CARRY_OUT(1)) u_c (.a(a), .b(b), .sum(sum_c),  .cout(cout_c));

  initial begin
    a = 8'hFF; b = 8'h01;
    #1;
    // No-carry version: wraps without carry_out
    if (sum_nc !== 8'h00) begin
      $display("TEST FAIL: no-carry sum expected 0x00, got %02h", sum_nc); fails++;
    end
    if (cout_nc !== 1'b0) begin
      $display("TEST FAIL: no-carry cout expected 0, got %b", cout_nc); fails++;
    end
    // Carry version: captures overflow
    if (sum_c !== 8'h00) begin
      $display("TEST FAIL: carry sum expected 0x00, got %02h", sum_c); fails++;
    end
    if (cout_c !== 1'b1) begin
      $display("TEST FAIL: carry cout expected 1, got %b", cout_c); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
