// dft_ctrl - TAP-driven DFT controller that makes the five scan and test control signals.
//
// Function: The module has the same five outputs and four test inputs as dft_ctrl_ports, plus the JTAG pins.
//   It holds jtag_tap (u_tap), dft_ctrl_ports (u_pins), a TCK clock gate (u_tck_cg) and a clock switch (u_clk_sw).
//   scan_mode_o and test_en_o are the pin value OR tap_scan. scan_rst_no is pin_scan_rst_n AND NOT rst_assert. rst_assert=1 drives it low.
//   scan_en_o is the TAP scan enable in serial mode outside pin scan mode, and the pin value otherwise.
//   test_clk_o is the glitch-free switch between tck_scan_gated and the pin test clock.
//   With the TAP idle, every output equals the pin value.
//   Pin scan mode (scan_mode_i = 1): the TAP flops are scanned, so every TAP control is masked with the pin and each
//   output equals the pin value or a constant, whatever the TAP flops hold. u_tck_mux drives the TCK domain (tck_dft_o)
//   from scan_clk_i, and scan_rst_ni resets that domain.
// Clocks and resets: u_sw_rst is a cdc_reset_sync on trst_ni in the TCK domain. Reset selects the pin clock.
//   u_sw_rst and u_clk_sw stay on the raw tck_i and are not scanned: they are in the clock and reset path.
// Caller rules:
//   - The scan_mode, test_en, scan_rst and scan_en outputs are TCK-launched quasi-static levels.
//     They cross into the functional domains without synchronisers on purpose.
//   - The tester contract of the clock switch is in dft_clk_switch.
//   - Change scan_mode_i only with tck_i = 0 and scan_clk_i = 0. Hold trst_ni = 0 through the whole pin scan session
//     and until after scan_mode_i returns to 0: with trst_ni = 1 at that moment, scanned TAP state stays in effect.
//   - tools/dft/check_scan_clk_rst.py lists the TCK-launched nets that can reach non-TAP logic. Add each new such net to that list.
// Doc: ds:mod:dft-ctrl

module dft_ctrl (
    // ── Stage 1a direct (parallel) pins ──────────────────────────────────────
    input  logic scan_mode_i,
    input  logic scan_en_i,
    input  logic scan_rst_ni,
    input  logic scan_clk_i,

    // ── JTAG pins ────────────────────────────────────────────────────────────
    input  logic tck_i,
    input  logic tms_i,
    input  logic tdi_i,
    input  logic trst_ni,
    output logic tdo_o,
    output logic tdo_oe_o,

    // ── Controls to the SoC (names identical to dft_ctrl_ports) ─────────────
    output logic scan_mode_o,
    output logic scan_en_o,
    output logic scan_rst_no,
    output logic test_en_o,
    output logic test_clk_o,
    output logic tck_dft_o,     // TCK-domain clock: tck_i, or scan_clk_i in pin scan mode

    // ── MBIST (Stage 4, section 16.5): TAP data registers and TCK-side crossing hooks ──────────
    output logic [28:0]  mbist_ctl_o,       // MBIST_CTRL update register
    output logic         mbist_wr_o,        // one-TCK-edge write strobe
    output logic         mbist_force_o,     // CPU clock-gate force (run & dom_cpu)
    output logic         mbist_rst_tck_n_o, // TCK-domain reset derived from trst_ni (FIFO write side)
    input  logic         mbist_wr_ready_i,
    input  logic [138:0] mbist_status_i
);

    // ── Pin leg (unchanged Stage 1a module) ──────────────────────────────────
    logic pin_scan_mode;
    logic pin_scan_en;
    logic pin_scan_rst_n;
    logic pin_test_en;
    logic pin_test_clk;

    dft_ctrl_ports u_pins (
        .scan_mode_i (scan_mode_i),
        .scan_en_i   (scan_en_i),
        .scan_rst_ni (scan_rst_ni),
        .scan_clk_i  (scan_clk_i),
        .scan_mode_o (pin_scan_mode),
        .scan_en_o   (pin_scan_en),
        .scan_rst_no (pin_scan_rst_n),
        .test_en_o   (pin_test_en),
        .test_clk_o  (pin_test_clk)
    );

    // ── TCK-domain test clock ────────────────────────────────────────────────
    // Pin scan only: the select is the pin, so the TAP-requested scan mode keeps the TAP on TCK.
    logic tck_dft;

    dft_clk_mux u_tck_mux (
        .func_clk_i (tck_i),
        .scan_clk_i (scan_clk_i),
        .sel_i      (scan_mode_i),
        .clk_o      (tck_dft)
    );

    assign tck_dft_o = tck_dft;

    // ── TAP ──────────────────────────────────────────────────────────────────
    logic tap_scan;
    logic tap_serial;
    logic tap_rst_assert;
    logic tap_scan_en;
    logic tap_shift_clk_en;
    logic tap_mbist_force;

    // Test visibility only (state_o), the parallel-select flag and chain_grp have
    // no consumer until Stage 2; kept as ports of jtag_tap for the unit suite.
    /* verilator lint_off UNUSEDSIGNAL */
    logic [3:0] tap_state;
    logic       tap_parallel;
    logic [1:0] tap_chain_grp;
    /* verilator lint_on  UNUSEDSIGNAL */

    jtag_tap u_tap (
        .tck_i          (tck_dft),
        .tms_i          (tms_i),
        .tdi_i          (tdi_i),
        .trst_ni        (trst_ni),
        .scan_mode_i    (scan_mode_i),
        .scan_rst_ni    (scan_rst_ni),
        .tdo_o          (tdo_o),
        .tdo_oe_o       (tdo_oe_o),
        .state_o        (tap_state),
        .scan_mode_o    (tap_scan),
        .serial_o       (tap_serial),
        .parallel_o     (tap_parallel),
        .rst_assert_o   (tap_rst_assert),
        .scan_en_o      (tap_scan_en),
        .shift_clk_en_o (tap_shift_clk_en),
        .chain_grp_o    (tap_chain_grp),
        .mbist_ctl_o      (mbist_ctl_o),
        .mbist_wr_o       (mbist_wr_o),
        .mbist_force_o    (tap_mbist_force),
        .mbist_wr_ready_i (mbist_wr_ready_i),
        .mbist_status_i   (mbist_status_i)
    );

    // ── TCK scan-clock gate ──────────────────────────────────────────────────
    logic tck_scan_gated;

    rv32i_clock_gate u_tck_cg (
        .en      (tap_shift_clk_en & ~scan_mode_i),
        .test_en (1'b0),
        .clk     (tck_i),
        .gclk    (tck_scan_gated)
    );

    // ── Glitch-free test-clock select (section 15.5) ─────────────────────────
    // Own TCK-domain reset synchroniser from trst_ni (scanmode_i = 0,
    // scan_rst_ni = 1): the switch resets with the TAP but jtag_tap is untouched.
    logic sw_rst_n;

    cdc_reset_sync #(
        .STAGES(2)
    ) u_sw_rst (
        .clk_i       (tck_i),
        .rst_n_i     (trst_ni),
        .scanmode_i  (1'b0),
        .scan_rst_ni (1'b1),
        .rst_n_o     (sw_rst_n)
    );

    // TCK-domain reset of the MBIST crossing: the pin reset in pin scan mode.
    dft_rst_mux u_tck_rm (
        .func_rst_n_i (sw_rst_n),
        .scan_rst_ni  (scan_rst_ni),
        .scan_mode_i  (scan_mode_i),
        .rst_n_o      (mbist_rst_tck_n_o)
    );

    dft_clk_switch u_clk_sw (
        .tck_i   (tck_i),
        .clk_a_i (tck_scan_gated),
        .clk_b_i (pin_test_clk),
        .sel_a_i (tap_serial & ~scan_mode_i),
        .rst_n_i (sw_rst_n),
        .clk_o   (test_clk_o)
    );

    // ── Combiner (section 15.4) ──────────────────────────────────────────────
    // scan_mode_o and test_en_o are OR terms, so the pin already masks tap_scan. The other TAP controls are
    // masked with the pin here.
    assign scan_mode_o   = pin_scan_mode | tap_scan;
    assign test_en_o     = pin_test_en   | tap_scan;
    assign scan_rst_no   = pin_scan_rst_n & ~(tap_rst_assert & ~scan_mode_i);
    assign scan_en_o     = (tap_serial & ~scan_mode_i) ? tap_scan_en : pin_scan_en;
    assign mbist_force_o = tap_mbist_force & ~scan_mode_i;

endmodule : dft_ctrl
