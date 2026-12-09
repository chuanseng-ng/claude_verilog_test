module tb; logic [7:0] a; logic [3:0] b; initial begin b = 4'hF; a = b; b = a; $finish; end endmodule
