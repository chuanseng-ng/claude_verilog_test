// SIMCASE top=tb expect=pass
// Generate-case selects one of three sub-blocks based on parameter N.
module gen_case_dut #(parameter int N = 4) (output logic [7:0] out);
  generate
    case (N)
      1: assign out = 8'h01;
      2: assign out = 8'h02;
      4: assign out = 8'h04;
      default: assign out = 8'hFF;
    endcase
  endgenerate
endmodule

module tb;
  logic [7:0] o1, o2, o4;
  gen_case_dut #(.N(1)) u1(.out(o1));
  gen_case_dut #(.N(2)) u2(.out(o2));
  gen_case_dut #(.N(4)) u4(.out(o4));

  initial begin
    #1;
    if (o1 !== 8'h01) begin $display("TEST FAIL: N=1 out=0x%0h", o1); $finish; end
    if (o2 !== 8'h02) begin $display("TEST FAIL: N=2 out=0x%0h", o2); $finish; end
    if (o4 !== 8'h04) begin $display("TEST FAIL: N=4 out=0x%0h", o4); $finish; end
    $display("TEST PASS");
  end
endmodule
