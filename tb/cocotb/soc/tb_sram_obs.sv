// tb_sram_obs.sv
// Standalone wrapper for sram_obs. It has no output port, so the wrapper reads the observe flops by
// hierarchical reference.
//   u_a  N=59, K=12  the sram_controller macro (all seven macro input groups)
//   u_b  N=48, K=12  the NPU weight-memory macro (port 1 is a tie-off)
//   u_c  N=3,  K=3   the smallest legal code: C(3,2) = 3 pairs for 3 bits
// Doc: tm:ch:dft-architecture
module tb_sram_obs (
    input  logic        clk_i,
    input  logic [58:0] a_i,
    input  logic [47:0] b_i,
    input  logic [2:0]  c_i,
    output logic [11:0] a_q_o,
    output logic [11:0] b_q_o,
    output logic [2:0]  c_q_o
);

    sram_obs #(.N(59), .K(12)) u_a (.clk_i(clk_i), .obs_i(a_i));
    sram_obs #(.N(48), .K(12)) u_b (.clk_i(clk_i), .obs_i(b_i));
    sram_obs #(.N(3),  .K(3))  u_c (.clk_i(clk_i), .obs_i(c_i));

    assign a_q_o = u_a.obs_q;
    assign b_q_o = u_b.obs_q;
    assign c_q_o = u_c.obs_q;

endmodule : tb_sram_obs
