// SIMCASE top=tb expect=pass
// DPI import with packed-array and open-array argument types — elaboration test.
import "DPI-C" function void dpi_write_arr(input  logic [31:0] data []);
import "DPI-C" function void dpi_read_arr (output logic [31:0] data []);

module tb;
  initial begin
    $display("TEST PASS");
    $finish;
  end
endmodule
