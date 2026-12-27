// sram_dout_bypass - test-mode bypass on the read data of one SRAM macro port.
//
// Function: with scan_mode_i = 0, dout_o is the macro read data. With scan_mode_i = 1, dout_o is the inverse of
//   hold_i, and no logic after this module can see the macro. A scan chain writes unknown data into an SRAM,
//   so a test cannot use the macro read data in scan capture.
//   hold_i must come from scan flops, one independent flop for each bit. The caches use their own read capture
//   registers, so the read-data comparators stay controllable bit by bit and the bypass adds no flop.
//   The inversion makes a capture differ from a hold, so a fault on the capture enable stays detectable.
// Parameters:
//   W  Read-data width.
// Clocks and resets: none; combinational. One 2:1 mux on the macro read path.
// Caller rules:
//   - Instantiate it next to the macro and give every consumer of the read data dout_o, including a memory
//     self-test comparator. The self-test then needs scan_mode_i = 0.
//   - hold_i must not depend on dout_o combinationally.
//   - scan_mode_i is quasi-static.
//   - dout_w carries (* keep *) so that synthesis keeps the mux as one point between the macro and its loads.
// Doc: tm:ch:dft-architecture

module sram_dout_bypass #(
    parameter int unsigned W = 32
) (
    input  logic         scan_mode_i,
    input  logic [W-1:0] macro_dout_i,
    input  logic [W-1:0] hold_i,
    output logic [W-1:0] dout_o
);

    (* keep *) logic [W-1:0] dout_w;

    assign dout_w = scan_mode_i ? ~hold_i : macro_dout_i;
    assign dout_o = dout_w;

endmodule : sram_dout_bypass
