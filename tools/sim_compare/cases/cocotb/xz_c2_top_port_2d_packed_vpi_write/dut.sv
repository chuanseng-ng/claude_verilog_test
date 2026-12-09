module dut (input logic [31:0] a1, input logic [3:0][7:0] a2, output logic [31:0] y1, output logic [31:0] y2, output logic [31:0] y3);
  // 1D packed input, part-select inside generate
  for (genvar l = 0; l < 4; l++) begin : g
    assign y1[8*l +: 8] = a1[8*l +: 8] + 8'd1;
    assign y2[8*l +: 8] = a2[l] + 8'd1;           // 2D packed input, element select inside generate
  end
  // 2D packed input, constant element select outside generate
  assign y3[7:0] = a2[0] + 8'd1;
  assign y3[15:8] = a2[1] + 8'd1;
  assign y3[23:16] = a2[2] + 8'd1;
  assign y3[31:24] = a2[3] + 8'd1;
endmodule
