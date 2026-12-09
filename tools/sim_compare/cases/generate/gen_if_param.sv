// SIMCASE top=tb expect=pass
// Generate-if selects one of two sub-blocks based on parameter MODE.
// Wrapper instantiated twice: once at MODE=1, once at MODE=0.

module dut_a (output logic [7:0] sig);
  assign sig = 8'hAA;
endmodule

module dut_b (output logic [7:0] sig);
  assign sig = 8'hBB;
endmodule

module dut_wrapper #(parameter int MODE = 1) (output logic [7:0] sig);
  generate
    if (MODE == 1) begin : active_a
      dut_a u_a(.sig(sig));
    end else begin : active_b
      dut_b u_b(.sig(sig));
    end
  endgenerate
endmodule

module tb;
  logic [7:0] sig1, sig0;
  dut_wrapper #(.MODE(1)) u1(.sig(sig1));
  dut_wrapper #(.MODE(0)) u0(.sig(sig0));

  initial begin
    #1;
    if (sig1 !== 8'hAA) begin $display("TEST FAIL: MODE=1 sig=0x%0h", sig1); $finish; end
    if (sig0 !== 8'hBB) begin $display("TEST FAIL: MODE=0 sig=0x%0h", sig0); $finish; end
    $display("TEST PASS");
  end
endmodule
