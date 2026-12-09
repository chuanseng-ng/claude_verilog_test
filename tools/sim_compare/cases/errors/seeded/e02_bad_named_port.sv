module sub(input logic i, output logic o); assign o = i; endmodule
module tb; logic a, b; sub u(.i(a), .o(b), .nonexistent(a)); initial $finish; endmodule
