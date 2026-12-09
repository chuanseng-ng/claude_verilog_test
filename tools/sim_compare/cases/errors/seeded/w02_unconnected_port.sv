module sub(input logic i, output logic o); assign o = i; endmodule
module tb; logic a; sub u(.i(a)); initial $finish; endmodule
