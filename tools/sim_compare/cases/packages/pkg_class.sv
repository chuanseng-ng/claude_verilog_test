// SIMCASE top=tb expect=pass
package classlib;
  class counter;
    int val;
    function new(int init = 0);
      val = init;
    endfunction
    function automatic void increment(int by = 1);
      val += by;
    endfunction
    function automatic int get();
      return val;
    endfunction
  endclass
endpackage

module tb;
  import classlib::counter;

  initial begin
    counter c;
    c = new(10);
    c.increment();
    c.increment(5);
    if (c.get() !== 16) begin
      $display("TEST FAIL: counter=%0d != 16", c.get());
      $finish;
    end
    $display("TEST PASS");
  end
endmodule
