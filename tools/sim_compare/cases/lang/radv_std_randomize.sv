// SIMCASE top=tb expect=pass
// std::randomize() with inline constraint (module-scope variables).
// LRM §18.14: std::randomize(v) with { constraint } randomizes v.
module tb;
  int v;
  int fail;
  initial begin
    fail = 0;
    for (int i = 0; i < 50; i++) begin
      if (!std::randomize(v) with { v inside {[1:7]}; }) begin
        $display("TEST FAIL: std::randomize returned 0");
        fail = 1;
        break;
      end
      if (!(v inside {[1:7]})) begin
        $display("TEST FAIL: v=%0d not in [1:7]", v);
        fail = 1;
      end
    end
    if (!fail) $display("TEST PASS");
  end
endmodule
