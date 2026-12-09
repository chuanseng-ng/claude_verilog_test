module tb; logic a; assign a = 1'b0; assign a = 1'b1; initial begin #1 $display("%b", a); $finish; end endmodule
