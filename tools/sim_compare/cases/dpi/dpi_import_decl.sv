// SIMCASE top=tb expect=pass
// DPI import declarations (elaboration only — no C runtime needed).
// If the simulator parses and elaborates these, it prints TEST PASS.
import "DPI-C" function int    dpi_add(int a, int b);
import "DPI-C" function real   dpi_sqrt(real x);
import "DPI-C" function string dpi_greet(string name);
import "DPI-C" function chandle dpi_alloc(int size);
import "DPI-C" function void   dpi_free(chandle h);
import "DPI-C" function bit    dpi_flag(bit v);

module tb;
  initial begin
    $display("TEST PASS");
    $finish;
  end
endmodule
