module tb; logic en = 0, d = 1, q; always_comb if (en) q = d; initial $finish; endmodule
