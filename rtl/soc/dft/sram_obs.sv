// sram_obs - passive observe flops on the input pins of one SRAM macro.
//
// Function: K flops sample the N macro-input nets on every rising edge of clk_i. Bit i of obs_i goes to
//   exactly two flops, a pair that no other bit uses. Flop j holds the XOR of the bits that tap it.
//   A fault on any one macro-input net, or on any two, therefore changes at least one flop. Scan
//   capture then moves that flop value to the chain, so the macro-input side of a black-boxed SRAM
//   becomes observable.
//   The module has no output. It cannot change the behaviour of the macro or the wrapper in any mode.
//   The pairs are the two-element subsets (a, b), a < b, of {0..K-1} in lexicographic order. Bit i takes pair i.
// Parameters:
//   N  Number of observed nets. Tap the nets that drive the macro pins, after mem_collar.
//   K  Number of observe flops. C(K,2) must be at least N. Elaboration stops if it is not.
// Clocks and resets: clk_i is the clock that drives the macro. The flops have no reset and no enable.
// Caller rules:
//   - Instantiate it only in the arm that holds the macro. Do not name the instance u_sram_macro.
//   - obs_q carries (* keep *). Without it synthesis deletes the flops because they have no fanout.
// Doc: tm:ch:dft-architecture

module sram_obs #(
    parameter int unsigned N = 59,
    parameter int unsigned K = 12
) (
    input logic         clk_i,
    input logic [N-1:0] obs_i
);

    // C(K,2) pairs must cover N bits. The $fatal runs at elaboration, outside an `initial` block.
    if (K < 2 || (K * (K - 1)) / 2 < N) begin : g_pairs_check
        $fatal(1, "sram_obs: K=%0d gives fewer than N=%0d unique pairs", K, N);
    end

    // Input bits that flop j taps. A constant function: the generate loop below calls it at elaboration only,
    // so the netlist holds fixed XOR trees and no runtime-indexed mux.
    function automatic logic [N-1:0] tap_mask(input int unsigned j);
        logic [N-1:0] m;
        int unsigned  idx;
        m   = '0;
        idx = 0;
        for (int unsigned a = 0; a < K; a++) begin
            for (int unsigned b = a + 1; b < K; b++) begin
                if (idx < N && (a == j || b == j)) m[idx] = 1'b1;
                idx++;
            end
        end
        return m;
    endfunction

    /* verilator lint_off UNUSEDSIGNAL */
    (* keep *) logic [K-1:0] obs_q;
    /* verilator lint_on  UNUSEDSIGNAL */

    // The trees must start at the observed nets themselves. See sram_obs_tap.
    logic [N-1:0] tap_w;

    sram_obs_tap #(.N(N)) u_tap (
        .net_i (obs_i),
        .tap_o (tap_w)
    );

    for (genvar j = 0; j < K; j++) begin : g_flop
        localparam logic [N-1:0] MASK = tap_mask(j);

        always_ff @(posedge clk_i) obs_q[j] <= ^(tap_w & MASK);
    end

endmodule : sram_obs

// sram_obs_tap - a feedthrough that synthesis cannot optimize across.
// Without it, synthesis can rebuild an XOR tree of sram_obs from signals upstream of a macro pin, and then a fault
// on that pin reaches no flop. The module holds no flop, so the names of the observe flops do not change.
/* verilator lint_off DECLFILENAME */
(* keep_hierarchy *)
module sram_obs_tap #(
    parameter int unsigned N = 59
) (
    input  logic [N-1:0] net_i,
    output logic [N-1:0] tap_o
);

    assign tap_o = net_i;

endmodule : sram_obs_tap
/* verilator lint_on DECLFILENAME */
