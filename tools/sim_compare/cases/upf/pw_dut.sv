`timescale 1ns/1ps
// A9 purpose-built power-aware DUT: always-on top (PD_TOP) + switchable
// domain (PD_SW = u_sw + u_ret). Plain always_ff registers, no initialisers.
module pw_blk (
  input  logic       clk, rst_n, en,
  input  logic [3:0] d,
  output logic [3:0] acc_o,
  output logic       flag_o
);
  logic [3:0] acc;
  logic       flag;
  always_ff @(posedge clk) begin
    if (!rst_n) begin acc <= 4'd0; flag <= 1'b0; end
    else if (en) begin acc <= acc + d; flag <= 1'b1; end
  end
  assign acc_o  = acc;
  assign flag_o = flag;
endmodule

module pw_ret (
  input  logic       clk, we,
  input  logic [3:0] d,
  output logic [3:0] q_o
);
  logic [3:0] r;
  always_ff @(posedge clk) if (we) r <= d;
  assign q_o = r;
endmodule

module pw_aon (
  input  logic       clk, rst_n,
  input  logic [3:0] d,
  output logic [3:0] q_o
);
  logic [3:0] r;
  always_ff @(posedge clk) if (!rst_n) r <= 4'd0; else r <= d;
  assign q_o = r;
endmodule

module pw_top (
  input  logic       clk, rst_n, en, we, iso_en, ret_save, ret_restore, sw_on,
  input  logic [3:0] d, rd,
  output logic [3:0] acc_o, ret_o, aon_o,
  output logic       flag_o
);
  pw_blk u_sw  (.clk(clk), .rst_n(rst_n), .en(en), .d(d), .acc_o(acc_o), .flag_o(flag_o));
  pw_ret u_ret (.clk(clk), .we(we), .d(rd), .q_o(ret_o));
  pw_aon u_aon (.clk(clk), .rst_n(rst_n), .d(d), .q_o(aon_o));
endmodule
