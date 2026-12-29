// mem_collar - input-side BIST collar for one OpenRAM macro with one RW port and one R port.
//
// Function: A 2:1 mux on every macro input is selected by bist_en_i. bist_en_i must be a flop output of mbist_ctrl.
//   With bist_en_i = 0 every output equals its functional input. The collar is a pass-through.
//   Macro read data is not muxed. It goes to the functional logic and to mbist_ctrl.
//   This file also holds mem_collar_rdreg, the register of that data for a controller that compares centrally.
// Parameters: AW, HAS_P1 and LOCAL_CMP.
//   HAS_P1 = 1: the BIST read element reads port 0 and port 1 at the same address.
//   HAS_P1 = 0: the port-1 outputs are constant tie-offs. Use it when the functional design ties port 1 off.
//   LOCAL_CMP = 1: the collar compares the read data. It takes x_rd_i, x_xm_i and x_bg_i and gives cmp_fail0_o and cmp_fail1_o.
//   It registers the read data with mem_collar_rdreg at the edge that ends the read cycle. x_*_i belong to the next cycle.
//   The cmp_fail*_o strobes are registered at the end of that cycle.
//   LOCAL_CMP = 0: tie the compare inputs and ignore the compare outputs.
// Clocks and resets: clk_i is the clock.
// Doc: ds:mod:mem-collar

module mem_collar #(
    parameter int unsigned AW     = 10,
    parameter bit          HAS_P1 = 1'b1,
    parameter bit          LOCAL_CMP = 1'b0
) (
    // ── BIST select and broadcast bus (from mbist_ctrl) ──────────────────────
    input  logic          bist_en_i,
    input  logic          b_ce_i,
    input  logic          b_we_i,
    input  logic [3:0]    b_wmask_i,
    input  logic [AW-1:0] b_addr_i,
    input  logic [31:0]   b_din_i,

    // ── Functional side (what the wrapper drove into the macro before) ───────
    input  logic          csb0_f_i,
    input  logic          web0_f_i,
    input  logic [3:0]    wmask0_f_i,
    input  logic [AW-1:0] addr0_f_i,
    input  logic [31:0]   din0_f_i,
    input  logic          csb1_f_i,
    input  logic [AW-1:0] addr1_f_i,

    // ── Local compare (LOCAL_CMP = 1; otherwise unused) ───────────────────────
    input  logic          clk_i,
    input  logic          x_rd_i,        // this cycle samples the data of a read: compare
    input  logic [3:0]    x_xm_i,        // byte-lane inversion of the expected word
    input  logic [2:0]    x_bg_i,        // background index of the expected word
    input  logic [31:0]   dout0_i,       // macro port-0 read data (the same net the functional logic reads)
    input  logic [31:0]   dout1_i,       // macro port-1 read data (HAS_P1 = 1 only)
    output logic          cmp_fail0_o,   // registered: port-0 data differed from the expected word
    output logic          cmp_fail1_o,   // registered: port-1 data differed (0 when HAS_P1 = 0)

    // ── Macro side ───────────────────────────────────────────────────────────
    output logic          csb0_m_o,
    output logic          web0_m_o,
    output logic [3:0]    wmask0_m_o,
    output logic [AW-1:0] addr0_m_o,
    output logic [31:0]   din0_m_o,
    output logic          csb1_m_o,
    output logic [AW-1:0] addr1_m_o
);

    assign csb0_m_o   = bist_en_i ? ~b_ce_i   : csb0_f_i;
    assign web0_m_o   = bist_en_i ? ~b_we_i   : web0_f_i;
    assign wmask0_m_o = bist_en_i ? b_wmask_i : wmask0_f_i;
    assign addr0_m_o  = bist_en_i ? b_addr_i  : addr0_f_i;
    assign din0_m_o   = bist_en_i ? b_din_i   : din0_f_i;

    if (HAS_P1) begin : g_p1
        // Port 1 reads whenever the BIST op is a read.
        assign csb1_m_o  = bist_en_i ? ~(b_ce_i & ~b_we_i) : csb1_f_i;
        assign addr1_m_o = bist_en_i ? b_addr_i            : addr1_f_i;
    end else begin : g_nop1
        // Functional port 1 is tied off in the wrapper: keep the tie-off values it passes in.
        assign csb1_m_o  = csb1_f_i;
        assign addr1_m_o = addr1_f_i;
    end

    // ── Local read-data comparator ───────────────────────────────────────────
    // Constant-label case function and a replication: no runtime-indexed mux. The pattern table duplicates
    // bg_pat() in mbist_ctrl.sv; a drift shows up as false fails on every all-pass run of the sweep test.
    function automatic logic [31:0] bg_pat(input logic [2:0] b);
        logic [31:0] r;
        unique case (b)
            3'd0:    r = 32'h0000_0000;
            3'd1:    r = 32'h5555_5555;
            3'd2:    r = 32'h3333_3333;
            3'd3:    r = 32'h0F0F_0F0F;
            3'd4:    r = 32'h00FF_00FF;
            3'd5:    r = 32'h0000_FFFF;
            default: r = 32'h0000_0000;
        endcase
        return r;
    endfunction

    if (LOCAL_CMP) begin : g_cmp
        logic [31:0] exp_w;
        logic [31:0] rd0_w;       // read data, one clock after the read cycle
        logic [31:0] rd1_w;
        logic        fail0_q;     // registered, drives the route to the controller
        logic        fail1_q;

        // The macro does not hold dout past the rising edge that ends the read cycle: register it there.
        mem_collar_rdreg u_mbist_rd0 (
            .clk_i     (clk_i),
            .bist_en_i (bist_en_i),
            .dout_i    (dout0_i),
            .dout_q_o  (rd0_w)
        );
        if (HAS_P1) begin : g_rd1
            mem_collar_rdreg u_mbist_rd1 (
                .clk_i     (clk_i),
                .bist_en_i (bist_en_i),
                .dout_i    (dout1_i),
                .dout_q_o  (rd1_w)
            );
        end else begin : g_nord1
            assign rd1_w = dout1_i;   // not compared: fail1_q is constant 0
        end

        assign exp_w = bg_pat(x_bg_i) ^ {{8{x_xm_i[3]}}, {8{x_xm_i[2]}}, {8{x_xm_i[1]}}, {8{x_xm_i[0]}}};

        // No reset pin (same contract as the reset-free mbist_ctrl): x_rd_i is 0 from the first edge with
        // run = 0, so both strobes are 0 one clock later.
        always_ff @(posedge clk_i) begin
            fail0_q <= x_rd_i && (|(rd0_w ^ exp_w));
            fail1_q <= HAS_P1 && x_rd_i && (|(rd1_w ^ exp_w));
        end

        assign cmp_fail0_o = fail0_q;
        assign cmp_fail1_o = fail1_q;
    end else begin : g_nocmp
        /* verilator lint_off UNUSEDSIGNAL */
        logic unused_cmp_w;
        assign unused_cmp_w = &{1'b0, clk_i, x_rd_i, x_xm_i, x_bg_i, dout0_i, dout1_i};
        /* verilator lint_on  UNUSEDSIGNAL */
        assign cmp_fail0_o = 1'b0;
        assign cmp_fail1_o = 1'b0;
    end

endmodule : mem_collar

// mem_collar_rdreg - register of one macro read port, beside the macro, on the way to the MBIST comparator
// (central in mbist_ctrl, or local in mem_collar). dout_q_o is dout_i of the cycle before while bist_en_i was 1,
// else 0; mbist_ctrl counts it in RD_LAT. It ends the half-cycle path of the falling-edge macro output. No reset: every read mbist_ctrl tags was captured with
// bist_en_i = 1. The AND keeps the data still outside BIST, and the unknown macro output out of a scan capture.
// One instance per compared port, only in the arm with the macro, named u_mbist_rd<port> (placement match).
// Doc: ds:mod:mem-collar

/* verilator lint_off DECLFILENAME */
module mem_collar_rdreg (
    input  logic        clk_i,
    input  logic        bist_en_i,
    input  logic [31:0] dout_i,       // macro read data
    output logic [31:0] dout_q_o      // to mbist_ctrl
);

    (* keep *) logic [31:0] rd_q;

    always_ff @(posedge clk_i) begin
        rd_q <= dout_i & {32{bist_en_i}};
    end

    assign dout_q_o = rd_q;

endmodule : mem_collar_rdreg
/* verilator lint_on DECLFILENAME */
