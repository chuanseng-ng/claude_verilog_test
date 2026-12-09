// Minimal repro: a hot for-loop in an initial block that reads/writes a block-local
// variable declared in that initial block ("logic [31:0] rnd;") is rejected by the bytecode
// compiler (XEZIM_PROC_LOOP_STATS: compiled=false reason=ident_lookup) and runs on the AST interpreter.
// Run: xezim --simulate min_ident_lookup.sv -s t -DLOCAL   (block-local rnd)
//      xezim --simulate min_ident_lookup.sv -s t            (module-scope rnd)
module t;
  localparam int N = 2000000;
  function automatic logic [31:0] lfsr32(input logic [31:0] s);
    lfsr32 = {s[30:0], s[31] ^ s[21] ^ s[1] ^ s[0]};
  endfunction
  logic [63:0] csum = 64'd0;
`ifndef LOCAL
  logic [31:0] rnd;
`endif
  initial begin
`ifdef LOCAL
    logic [31:0] rnd;
`endif
    rnd = 32'h0BAD_F00D;
    for (int k = 0; k < N; k++) begin
      rnd  = lfsr32(rnd);
      csum = csum + {32'd0, rnd};
    end
    $display("CHECKSUM %h", csum);
    $finish;
  end
endmodule
