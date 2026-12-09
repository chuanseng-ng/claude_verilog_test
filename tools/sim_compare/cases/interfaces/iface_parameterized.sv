// SIMCASE top=tb expect=pass
interface wide_if #(parameter int WIDTH = 8);
  logic [WIDTH-1:0] data;
endinterface

module tb;
  wide_if #(.WIDTH(16)) bif16();
  wide_if #(.WIDTH(4))  bif4();

  initial begin
    int b16, b4;
    bif16.data = '0;
    bif4.data  = '0;
    b16 = $bits(bif16.data);
    b4  = $bits(bif4.data);
    if (b16 === 16 && b4 === 4)
      $display("TEST PASS");
    else
      $display("TEST FAIL: bits16=%0d bits4=%0d", b16, b4);
    $finish;
  end
endmodule
