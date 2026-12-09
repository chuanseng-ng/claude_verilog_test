module sub(input logic i); assign i = 1'b1; endmodule
module tb; logic a; sub u(.i(a)); initial $finish; endmodule
