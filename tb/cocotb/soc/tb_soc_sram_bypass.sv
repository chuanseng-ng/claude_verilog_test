// tb_soc_sram_bypass.sv
// sram_controller and npu_weight_mem side by side, for the read-data bypass checks of the two SoC-fabric SRAMs.
// With +define+SRAM_SKY130 both use the 4 KB macro model. Without it both use their behavioural arm.
// NO_SCAN_PORT leaves scan_mode_i unconnected, to run the suite against RTL without the port.
// Doc: tm:ch:dft-architecture

module tb_soc_sram_bypass
    import axi_pkg::*;
(
    input  logic clk,
    input  logic rst_n,
    input  logic scan_mode_i  /* verilator lint_off UNUSEDSIGNAL */,

    // sram_controller: AXI4 slave
    input  logic [AXI_ID_WIDTH-1:0]   s_awid,
    input  logic [AXI_ADDR_WIDTH-1:0] s_awaddr,
    input  logic [AXI_LEN_WIDTH-1:0]  s_awlen,
    input  logic [2:0]                s_awsize,
    input  logic [1:0]                s_awburst,
    input  logic                      s_awvalid,
    output logic                      s_awready,
    input  logic [AXI_DATA_WIDTH-1:0] s_wdata,
    input  logic [AXI_STRB_WIDTH-1:0] s_wstrb,
    input  logic                      s_wlast,
    input  logic                      s_wvalid,
    output logic                      s_wready,
    output logic [AXI_ID_WIDTH-1:0]   s_bid,
    output logic [1:0]                s_bresp,
    output logic                      s_bvalid,
    input  logic                      s_bready,
    input  logic [AXI_ID_WIDTH-1:0]   s_arid,
    input  logic [AXI_ADDR_WIDTH-1:0] s_araddr,
    input  logic [AXI_LEN_WIDTH-1:0]  s_arlen,
    input  logic [2:0]                s_arsize,
    input  logic [1:0]                s_arburst,
    input  logic                      s_arvalid,
    output logic                      s_arready,
    output logic [AXI_ID_WIDTH-1:0]   s_rid,
    output logic [AXI_DATA_WIDTH-1:0] s_rdata,
    output logic [1:0]                s_rresp,
    output logic                      s_rlast,
    output logic                      s_rvalid,
    input  logic                      s_rready,

    // npu_weight_mem: functional ports
    input  logic        wm_wr_en_i,
    input  logic [9:0]  wm_wr_addr_i,
    input  logic [31:0] wm_wr_data_i,
    input  logic        wm_rd_en_i,
    input  logic [9:0]  wm_rd_addr_i,
    output logic [31:0] wm_rd_data_o,

    // One MBIST bus for both memories
    input  logic        mb_en_i,
    input  logic        mb_ce_i,
    input  logic        mb_we_i,
    input  logic [3:0]  mb_wmask_i,
    input  logic [9:0]  mb_addr_i,
    input  logic [31:0] mb_din_i,
    output logic [31:0] mb_sram_dout0_o,
    output logic [31:0] mb_sram_dout1_o,
    output logic [31:0] mb_npu_dout0_o
);

    sram_controller #(
        .MEM_WORDS (1024)
    ) u_sram (
        .clk         (clk),
        .rst_n       (rst_n),
`ifndef NO_SCAN_PORT
        .scan_mode_i (scan_mode_i),
`endif
        .s_awid      (s_awid),
        .s_awaddr    (s_awaddr),
        .s_awlen     (s_awlen),
        .s_awsize    (s_awsize),
        .s_awburst   (s_awburst),
        .s_awvalid   (s_awvalid),
        .s_awready   (s_awready),
        .s_wdata     (s_wdata),
        .s_wstrb     (s_wstrb),
        .s_wlast     (s_wlast),
        .s_wvalid    (s_wvalid),
        .s_wready    (s_wready),
        .s_bid       (s_bid),
        .s_bresp     (s_bresp),
        .s_bvalid    (s_bvalid),
        .s_bready    (s_bready),
        .s_arid      (s_arid),
        .s_araddr    (s_araddr),
        .s_arlen     (s_arlen),
        .s_arsize    (s_arsize),
        .s_arburst   (s_arburst),
        .s_arvalid   (s_arvalid),
        .s_arready   (s_arready),
        .s_rid       (s_rid),
        .s_rdata     (s_rdata),
        .s_rresp     (s_rresp),
        .s_rlast     (s_rlast),
        .s_rvalid    (s_rvalid),
        .s_rready    (s_rready),
        .mb_en_i     (mb_en_i),
        .mb_ce_i     (mb_ce_i),
        .mb_we_i     (mb_we_i),
        .mb_wmask_i  (mb_wmask_i),
        .mb_addr_i   (mb_addr_i),
        .mb_din_i    (mb_din_i),
        .mb_dout0_o  (mb_sram_dout0_o),
        .mb_dout1_o  (mb_sram_dout1_o)
    );

    npu_weight_mem u_wmem (
        .clk         (clk),
`ifndef NO_SCAN_PORT
        .scan_mode_i (scan_mode_i),
`endif
        .wr_en_i     (wm_wr_en_i),
        .wr_addr_i   (wm_wr_addr_i),
        .wr_data_i   (wm_wr_data_i),
        .rd_en_i     (wm_rd_en_i),
        .rd_addr_i   (wm_rd_addr_i),
        .rd_data_o   (wm_rd_data_o),
        .mb_en_i     (mb_en_i),
        .mb_ce_i     (mb_ce_i),
        .mb_we_i     (mb_we_i),
        .mb_wmask_i  (mb_wmask_i),
        .mb_addr_i   (mb_addr_i),
        .mb_din_i    (mb_din_i),
        .mb_dout0_o  (mb_npu_dout0_o)
    );

endmodule : tb_soc_sram_bypass
