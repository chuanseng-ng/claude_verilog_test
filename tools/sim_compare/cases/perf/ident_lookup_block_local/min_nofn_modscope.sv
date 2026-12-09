module t;
  logic [63:0] csum = 64'd0; logic [31:0] rnd;
  initial begin
    rnd = 32'h0BADF00D;
    for (int k = 0; k < 200000; k++) begin
      rnd  = rnd * 3 + 1;
      csum = csum + {32'd0, rnd};
    end
    $display("CHECKSUM %h", csum); $finish;
  end
endmodule
