// tb_mbist_cpu_macro.sv
// DFT Stage 4 (Doc: tm:ch:dft-architecture): the REAL CPU hard-macro MBIST path.
//
//   dft_ctrl (jtag_tap) --MBIST_CTRL/STATUS--> soc_mbist (CPU_PRESENT = 1: cpu_core_clk control-word crossing,
//       status return) --mbist_run_i / mbist_cfg_i--> rv32i_cpu_top --mbist_status_o--> soc_mbist
//   rv32i_cpu_top is built with +define+SRAM_SKY130: its mbist_ctrl (N_MEM = 10, AW = 8, reset-free) drives the ten
//   mem_collar instances of the I$ / D$ in front of ten fault-injecting stand-ins that carry the real
//   sky130_sram_1kbyte_1rw1r_32x256_8 module name (sram_fi_core).
//
// The macro clock is cpu_gated_clk: clk_i through an rv32i_clock_gate whose enable is the PMU stand-in
// pmu_clk_en_i OR the TAP-launched mbist_force (soc_top: cpu_cg_en), so the suite can prove that an MBIST run
// opens a PMU-closed gate. The core-domain controller is not built (soc_mbist N_MEM = 1, memory data tied 0, never
// selected: dom_core = 0). The AXI master is parked while cocotb leaves the m_* inputs at 0: the CPU then idles after
// its first fetch request. A memory model on m_* gives real cache traffic. tb_sram_obs_sample samples the input pins
// of the ten macros, so the suite can check the sram_obs flops against them.
module tb_mbist_cpu_macro (
    input  logic tck_i,
    input  logic tms_i,
    input  logic tdi_i,
    input  logic trst_ni,
    input  logic scan_clk_i,   // idle low
    input  logic cpu_scan_force_i,  // 1 = hold the macro scan_mode_i high; the TAP is not affected
    output logic tdo_o,
    output logic tdo_oe_o,

    input  logic clk_i,        // ungated CPU clock (cpu_core_clk)
    input  logic rst_n_i,      // CPU-domain reset (cpu_domain_rst_n)
    input  logic pmu_clk_en_i, // stand-in for cpu_gated_clk_en
    input  logic pmu_rst_n_i,  // stand-in for the PMU-driven part of cpu_domain_rst_n (macro reset only; the MBIST holding register is NOT reset by it)
    output logic gclk_o,       // the macro's clk_i
    output logic mbist_force_o,
    output logic bist_en_o,    // the macro controller's collar select (hierarchical alias)
    output logic arvalid_o,    // the CPU asks for a fetch or a refill: proves the macro is alive

    // AXI4 memory side of the CPU, driven by cocotb. All 0 = parked master.
    input  logic        m_awready,
    input  logic        m_wready,
    input  logic        m_bid,
    input  logic [1:0]  m_bresp,
    input  logic        m_bvalid,
    input  logic        m_arready,
    input  logic        m_rid,
    input  logic [31:0] m_rdata,
    input  logic [1:0]  m_rresp,
    input  logic        m_rlast,
    input  logic        m_rvalid,

    // sram_obs check. Index: 0 I$ tag, 1..4 I$ data, 5 D$ tag, 6..9 D$ data.
    output logic [459:0] obs_pins_o,   // 46 bits per macro: {csb0, web0, wmask0, addr0, din0} at its last clock edge
    output logic [109:0] obs_q_o,      // 11 bits per macro: the sram_obs flops
    output logic [9:0]   obs_valid_o   // the macro has had a clock edge
);

    logic [28:0]  mbist_ctl;
    logic         mbist_wr;
    logic         mbist_rst_tck_n;
    logic         mbist_wr_ready;
    logic         tck_dft;
    logic [138:0] mbist_status;
    logic         dft_scan_mode;
    logic         dft_scan_en;
    logic         dft_scan_rst_n;
    logic         dft_test_en;
    logic         dft_test_clk;

    dft_ctrl u_dft (
        .scan_mode_i       (1'b0),
        .scan_en_i         (1'b0),
        .scan_rst_ni       (1'b1),
        .scan_clk_i        (scan_clk_i),
        .tck_i             (tck_i),
        .tms_i             (tms_i),
        .tdi_i             (tdi_i),
        .trst_ni           (trst_ni),
        .tdo_o             (tdo_o),
        .tdo_oe_o          (tdo_oe_o),
        .scan_mode_o       (dft_scan_mode),
        .scan_en_o         (dft_scan_en),
        .scan_rst_no       (dft_scan_rst_n),
        .test_en_o         (dft_test_en),
        .test_clk_o        (dft_test_clk),
        .tck_dft_o         (tck_dft),
        .mbist_ctl_o       (mbist_ctl),
        .mbist_wr_o        (mbist_wr),
        .mbist_force_o     (mbist_force_o),
        .mbist_rst_tck_n_o (mbist_rst_tck_n),
        .mbist_wr_ready_i  (mbist_wr_ready),
        .mbist_status_i    (mbist_status)
    );

    logic        cpu_run;
    logic [25:0] cpu_cfg;
    logic [68:0] cpu_status;
    /* verilator lint_off UNUSEDSIGNAL */
    logic        cpu_ctl_rst_n;
    logic        core_bist_en;
    logic        core_ce;
    logic        core_we;
    logic [3:0]  core_wmask;
    logic [1:0]  core_addr;
    logic [31:0] core_din;
    /* verilator lint_on  UNUSEDSIGNAL */

    soc_mbist #(
        .CPU_PRESENT (1'b1),
        .N_MEM       (1),
        .AW          (2),
        .P1_MASK     (1'b0)
    ) u_mbist (
        .tck_i            (tck_dft),
        .pin_scan_i       (1'b0),
        .rst_tck_n_i      (mbist_rst_tck_n),
        .mbist_ctl_i      (mbist_ctl),
        .mbist_wr_i       (mbist_wr),
        .mbist_wr_ready_o (mbist_wr_ready),
        .mbist_status_o   (mbist_status),
        .trst_ni          (trst_ni),
        .scan_mode_i      (dft_scan_mode),
        .scan_rst_ni      (dft_scan_rst_n),
        .core_clk_i       (clk_i),
        .core_rst_n_i     (rst_n_i),
        .bist_en_o        (core_bist_en),
        .b_ce_o           (core_ce),
        .b_we_o           (core_we),
        .b_wmask_o        (core_wmask),
        .b_addr_o         (core_addr),
        .b_din_o          (core_din),
        .dout0_i          (32'd0),
        .dout1_i          (32'd0),
        .cpu_clk_i        (clk_i),
        .cpu_rst_n_i      (rst_n_i),
        .cpu_run_o        (cpu_run),
        .cpu_cfg_o        (cpu_cfg),
        .cpu_ctl_rst_n_o  (cpu_ctl_rst_n),
        .cpu_status_i     (cpu_status)
    );

    // CPU clock gate: PMU enable OR the TAP-launched MBIST force (soc_top cpu_cg_en), test_en as in soc_top.
    logic cg_en;
    assign cg_en = pmu_clk_en_i | mbist_force_o | cpu_status[0] | cpu_status[1];  // soc_top: cpu_mbist_busy

    rv32i_clock_gate #(.HARD_ROOT(1'b0)) u_cpu_cg (
        .en      (cg_en),
        .test_en (dft_test_en),
        .clk     (clk_i),
        .gclk    (gclk_o)
    );

    /* verilator lint_off UNUSEDSIGNAL */
    logic [31:0] m_awaddr, m_wdata, m_araddr, commit_pc, commit_insn, dbg_rs1, dbg_rs2, apb_prdata;
    logic [7:0]  m_awlen, m_arlen;
    logic [2:0]  axi_awsize, axi_arsize;
    logic [1:0]  axi_awburst, axi_arburst;
    logic [3:0]  m_wstrb, trap_cause, dbg_state;
    logic        m_awvalid, m_wlast, m_wvalid, m_bready, m_rready, m_arvalid;
    logic        m_awid, m_arid;   // the CPU master has no ID signals
    logic        apb_pready, apb_pslverr, commit_valid, trap_taken;
    logic        dbg_br, dbg_tbj, dbg_pcsrc, dbg_ebreak;
    logic [1:0]  scan_out;
    /* verilator lint_on  UNUSEDSIGNAL */

    logic macro_rst_n;
    assign macro_rst_n = rst_n_i & pmu_rst_n_i;   // soc_top: cpu_domain_rst_n

    rv32i_cpu_top #(
        .RESET_PC (32'h0000_1000)
    ) u_cpu (
        .clk_i                    (gclk_o),
        .rst_n_i                  (macro_rst_n),
        .axi_awaddr_o             (m_awaddr),
        .axi_awlen_o              (m_awlen),
        .axi_awsize_o             (axi_awsize),
        .axi_awburst_o            (axi_awburst),
        .axi_awvalid_o            (m_awvalid),
        .axi_awready_i            (m_awready),
        .axi_wdata_o              (m_wdata),
        .axi_wstrb_o              (m_wstrb),
        .axi_wlast_o              (m_wlast),
        .axi_wvalid_o             (m_wvalid),
        .axi_wready_i             (m_wready),
        .axi_bresp_i              (m_bresp),
        .axi_bvalid_i             (m_bvalid),
        .axi_bready_o             (m_bready),
        .axi_araddr_o             (m_araddr),
        .axi_arlen_o              (m_arlen),
        .axi_arsize_o             (axi_arsize),
        .axi_arburst_o            (axi_arburst),
        .axi_arvalid_o            (m_arvalid),
        .axi_arready_i            (m_arready),
        .axi_rdata_i              (m_rdata),
        .axi_rresp_i              (m_rresp),
        .axi_rvalid_i             (m_rvalid),
        .axi_rlast_i              (m_rlast),
        .axi_rready_o             (m_rready),
        .apb_paddr_i              (12'd0),
        .apb_psel_i               (1'b0),
        .apb_penable_i            (1'b0),
        .apb_pwrite_i             (1'b0),
        .apb_pwdata_i             (32'd0),
        .apb_prdata_o             (apb_prdata),
        .apb_pready_o             (apb_pready),
        .apb_pslverr_o            (apb_pslverr),
        .commit_valid_o           (commit_valid),
        .commit_pc_o              (commit_pc),
        .commit_insn_o            (commit_insn),
        .trap_taken_o             (trap_taken),
        .trap_cause_o             (trap_cause),
        .debug_rs1_data_o         (dbg_rs1),
        .debug_rs2_data_o         (dbg_rs2),
        .debug_branch_taken_o     (dbg_br),
        .debug_take_branch_jump_o (dbg_tbj),
        .debug_pc_src_o           (dbg_pcsrc),
        .debug_state_o            (dbg_state),
        .debug_ebreak_o           (dbg_ebreak),
        .ext_irq_i                (1'b0),
        .timer_irq_i              (1'b0),
        .scan_mode_i              (dft_scan_mode | cpu_scan_force_i),
        .scan_en_i                (dft_scan_en),
        .scan_in_i                (2'b00),
        .scan_out_o               (scan_out),
        .mbist_run_i              (cpu_run),
        .mbist_cfg_i              (cpu_cfg),
        .mbist_status_o           (cpu_status)
    );

    assign bist_en_o = u_cpu.mb_en_w;
    assign arvalid_o = m_arvalid;
    assign m_awid    = 1'b0;
    assign m_arid    = 1'b0;

    // Macro input pins, sampled on the macro clock pin, and the observe flops of the same macro.
    tb_sram_obs_sample u_obs_sample0 (
        .clk_i    (u_cpu.u_core.u_icache.u_tag_sram.clk0),
        .pins_i   ({u_cpu.u_core.u_icache.u_tag_sram.csb0, u_cpu.u_core.u_icache.u_tag_sram.web0, u_cpu.u_core.u_icache.u_tag_sram.wmask0, u_cpu.u_core.u_icache.u_tag_sram.addr0, u_cpu.u_core.u_icache.u_tag_sram.din0}),
        .pins_q_o (obs_pins_o[0 +: 46]),
        .valid_o  (obs_valid_o[0])
    );
    assign obs_q_o[0 +: 11] = u_cpu.u_core.u_icache.u_tag_obs.obs_q;
    tb_sram_obs_sample u_obs_sample1 (
        .clk_i    (u_cpu.u_core.u_icache.gen_data_sram[0].u_data_sram.clk0),
        .pins_i   ({u_cpu.u_core.u_icache.gen_data_sram[0].u_data_sram.csb0, u_cpu.u_core.u_icache.gen_data_sram[0].u_data_sram.web0, u_cpu.u_core.u_icache.gen_data_sram[0].u_data_sram.wmask0, u_cpu.u_core.u_icache.gen_data_sram[0].u_data_sram.addr0, u_cpu.u_core.u_icache.gen_data_sram[0].u_data_sram.din0}),
        .pins_q_o (obs_pins_o[46 +: 46]),
        .valid_o  (obs_valid_o[1])
    );
    assign obs_q_o[11 +: 11] = u_cpu.u_core.u_icache.gen_data_sram[0].u_data_obs.obs_q;
    tb_sram_obs_sample u_obs_sample2 (
        .clk_i    (u_cpu.u_core.u_icache.gen_data_sram[1].u_data_sram.clk0),
        .pins_i   ({u_cpu.u_core.u_icache.gen_data_sram[1].u_data_sram.csb0, u_cpu.u_core.u_icache.gen_data_sram[1].u_data_sram.web0, u_cpu.u_core.u_icache.gen_data_sram[1].u_data_sram.wmask0, u_cpu.u_core.u_icache.gen_data_sram[1].u_data_sram.addr0, u_cpu.u_core.u_icache.gen_data_sram[1].u_data_sram.din0}),
        .pins_q_o (obs_pins_o[92 +: 46]),
        .valid_o  (obs_valid_o[2])
    );
    assign obs_q_o[22 +: 11] = u_cpu.u_core.u_icache.gen_data_sram[1].u_data_obs.obs_q;
    tb_sram_obs_sample u_obs_sample3 (
        .clk_i    (u_cpu.u_core.u_icache.gen_data_sram[2].u_data_sram.clk0),
        .pins_i   ({u_cpu.u_core.u_icache.gen_data_sram[2].u_data_sram.csb0, u_cpu.u_core.u_icache.gen_data_sram[2].u_data_sram.web0, u_cpu.u_core.u_icache.gen_data_sram[2].u_data_sram.wmask0, u_cpu.u_core.u_icache.gen_data_sram[2].u_data_sram.addr0, u_cpu.u_core.u_icache.gen_data_sram[2].u_data_sram.din0}),
        .pins_q_o (obs_pins_o[138 +: 46]),
        .valid_o  (obs_valid_o[3])
    );
    assign obs_q_o[33 +: 11] = u_cpu.u_core.u_icache.gen_data_sram[2].u_data_obs.obs_q;
    tb_sram_obs_sample u_obs_sample4 (
        .clk_i    (u_cpu.u_core.u_icache.gen_data_sram[3].u_data_sram.clk0),
        .pins_i   ({u_cpu.u_core.u_icache.gen_data_sram[3].u_data_sram.csb0, u_cpu.u_core.u_icache.gen_data_sram[3].u_data_sram.web0, u_cpu.u_core.u_icache.gen_data_sram[3].u_data_sram.wmask0, u_cpu.u_core.u_icache.gen_data_sram[3].u_data_sram.addr0, u_cpu.u_core.u_icache.gen_data_sram[3].u_data_sram.din0}),
        .pins_q_o (obs_pins_o[184 +: 46]),
        .valid_o  (obs_valid_o[4])
    );
    assign obs_q_o[44 +: 11] = u_cpu.u_core.u_icache.gen_data_sram[3].u_data_obs.obs_q;
    tb_sram_obs_sample u_obs_sample5 (
        .clk_i    (u_cpu.u_core.u_dcache.u_tag_sram.clk0),
        .pins_i   ({u_cpu.u_core.u_dcache.u_tag_sram.csb0, u_cpu.u_core.u_dcache.u_tag_sram.web0, u_cpu.u_core.u_dcache.u_tag_sram.wmask0, u_cpu.u_core.u_dcache.u_tag_sram.addr0, u_cpu.u_core.u_dcache.u_tag_sram.din0}),
        .pins_q_o (obs_pins_o[230 +: 46]),
        .valid_o  (obs_valid_o[5])
    );
    assign obs_q_o[55 +: 11] = u_cpu.u_core.u_dcache.u_tag_obs.obs_q;
    tb_sram_obs_sample u_obs_sample6 (
        .clk_i    (u_cpu.u_core.u_dcache.gen_data_sram[0].u_data_sram.clk0),
        .pins_i   ({u_cpu.u_core.u_dcache.gen_data_sram[0].u_data_sram.csb0, u_cpu.u_core.u_dcache.gen_data_sram[0].u_data_sram.web0, u_cpu.u_core.u_dcache.gen_data_sram[0].u_data_sram.wmask0, u_cpu.u_core.u_dcache.gen_data_sram[0].u_data_sram.addr0, u_cpu.u_core.u_dcache.gen_data_sram[0].u_data_sram.din0}),
        .pins_q_o (obs_pins_o[276 +: 46]),
        .valid_o  (obs_valid_o[6])
    );
    assign obs_q_o[66 +: 11] = u_cpu.u_core.u_dcache.gen_data_sram[0].u_data_obs.obs_q;
    tb_sram_obs_sample u_obs_sample7 (
        .clk_i    (u_cpu.u_core.u_dcache.gen_data_sram[1].u_data_sram.clk0),
        .pins_i   ({u_cpu.u_core.u_dcache.gen_data_sram[1].u_data_sram.csb0, u_cpu.u_core.u_dcache.gen_data_sram[1].u_data_sram.web0, u_cpu.u_core.u_dcache.gen_data_sram[1].u_data_sram.wmask0, u_cpu.u_core.u_dcache.gen_data_sram[1].u_data_sram.addr0, u_cpu.u_core.u_dcache.gen_data_sram[1].u_data_sram.din0}),
        .pins_q_o (obs_pins_o[322 +: 46]),
        .valid_o  (obs_valid_o[7])
    );
    assign obs_q_o[77 +: 11] = u_cpu.u_core.u_dcache.gen_data_sram[1].u_data_obs.obs_q;
    tb_sram_obs_sample u_obs_sample8 (
        .clk_i    (u_cpu.u_core.u_dcache.gen_data_sram[2].u_data_sram.clk0),
        .pins_i   ({u_cpu.u_core.u_dcache.gen_data_sram[2].u_data_sram.csb0, u_cpu.u_core.u_dcache.gen_data_sram[2].u_data_sram.web0, u_cpu.u_core.u_dcache.gen_data_sram[2].u_data_sram.wmask0, u_cpu.u_core.u_dcache.gen_data_sram[2].u_data_sram.addr0, u_cpu.u_core.u_dcache.gen_data_sram[2].u_data_sram.din0}),
        .pins_q_o (obs_pins_o[368 +: 46]),
        .valid_o  (obs_valid_o[8])
    );
    assign obs_q_o[88 +: 11] = u_cpu.u_core.u_dcache.gen_data_sram[2].u_data_obs.obs_q;
    tb_sram_obs_sample u_obs_sample9 (
        .clk_i    (u_cpu.u_core.u_dcache.gen_data_sram[3].u_data_sram.clk0),
        .pins_i   ({u_cpu.u_core.u_dcache.gen_data_sram[3].u_data_sram.csb0, u_cpu.u_core.u_dcache.gen_data_sram[3].u_data_sram.web0, u_cpu.u_core.u_dcache.gen_data_sram[3].u_data_sram.wmask0, u_cpu.u_core.u_dcache.gen_data_sram[3].u_data_sram.addr0, u_cpu.u_core.u_dcache.gen_data_sram[3].u_data_sram.din0}),
        .pins_q_o (obs_pins_o[414 +: 46]),
        .valid_o  (obs_valid_o[9])
    );
    assign obs_q_o[99 +: 11] = u_cpu.u_core.u_dcache.gen_data_sram[3].u_data_obs.obs_q;

endmodule : tb_mbist_cpu_macro

// Reference sample of the input pins of one macro, on the edge at which its observe flops sample.
module tb_sram_obs_sample (
    input  logic        clk_i,
    input  logic [45:0] pins_i,
    output logic [45:0] pins_q_o,
    output logic        valid_o
);

    initial valid_o = 1'b0;

    always_ff @(posedge clk_i) begin
        pins_q_o <= pins_i;
        valid_o  <= 1'b1;
    end

endmodule : tb_sram_obs_sample
