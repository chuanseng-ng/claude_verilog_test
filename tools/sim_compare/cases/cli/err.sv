module tb; initial begin #1 $error("bad"); #1 $display("after"); $finish; end endmodule
