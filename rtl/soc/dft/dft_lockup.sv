// dft_lockup - lock-up latch on a data path whose launch clock and capture clock have unequal trees in pin scan mode.
//
// Function: q_o follows d_i while the latch is open. The latch closes while pin_scan_i and clk_i are both 1.
//   With pin_scan_i = 0 the latch is always open: q_o equals d_i and the module has no function.
//   With pin_scan_i = 1 the capture side takes, on a rising edge, the value that d_i had while clk_i was low.
//   With USE_SKY130_CLKCELLS each bit is a hand-instantiated library latch (dlxtp_1, open while GATE is high).
// Parameters: WIDTH.
// Caller rules:
//   - clk_i is the launch clock of d_i, after the test-clock mux.
//   - pin_scan_i is quasi-static. Change it while clk_i is low.
//   - In pin scan mode the high time of clk_i must be longer than the skew of the capture tree against clk_i.
// Doc: ds:mod:dft-lockup

module dft_lockup #(
    parameter int unsigned WIDTH = 1
) (
    input  logic             clk_i,        // launch clock of the data
    input  logic             pin_scan_i,   // 1 = pin scan mode
    input  logic [WIDTH-1:0] d_i,
    output logic [WIDTH-1:0] q_o
);

    logic gate_w;

    assign gate_w = ~(clk_i & pin_scan_i);  // functional mode: constant 1, the latch is open

`ifdef USE_SKY130_CLKCELLS
    for (genvar i = 0; i < WIDTH; i++) begin : g_bit
        sky130_fd_sc_hd__dlxtp_1 u_lat (.GATE(gate_w), .D(d_i[i]), .Q(q_o[i]));
    end
`else
    // A parent that ties pin_scan_i to 0 makes the latch a wire, which is correct there.
    /* verilator lint_off NOLATCH */
    always_latch begin
        if (gate_w) begin
            q_o = d_i;
        end
    end
    /* verilator lint_on NOLATCH */
`endif

endmodule : dft_lockup
