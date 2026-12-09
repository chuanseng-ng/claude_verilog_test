// SIMCASE top=tb timeout=30 expect=pass
// A call to a method the class does not declare must be a compile/elaboration error (IEEE 1800-2017 8.x, 13.5):
// this case compiles ONLY if the tool is lenient. A conforming tool stops with an error; PASS here = lenient.
// (Observed: xezim compiles and runs, xrun/VCS reject it.)
class k; function int f(); return 1; endfunction endclass
module tb;
  k o = new();
  int r;
  initial begin
    r = o.no_such_method();
    $display("TEST PASS");
    $finish;
  end
endmodule
