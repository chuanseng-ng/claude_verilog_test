// SIMCASE top=tb expect=pass
// chandle as function return type and argument; pass null, compare
module tb;
  function automatic chandle pass_through(chandle h);
    return h;
  endfunction

  initial begin
    chandle a, b;
    a = null;
    b = pass_through(a);
    if (b === null)
      $display("TEST PASS");
    else
      $display("TEST FAIL: pass_through(null) != null");
    $finish;
  end
endmodule
