module tb; logic clk=0; always #1 clk=~clk; logic a=0;
 assert property (@(posedge clk) a) else $display("assert failed");
 initial begin #10 $finish; end endmodule
