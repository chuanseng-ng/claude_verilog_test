// SIMCASE top=tb expect=pass
// DPI export declarations; functions defined in SV, exported to C name.
// Elaboration-only: no C caller needed to compile this.
export "DPI-C" function sv_add;
export "DPI-C" function sv_identity;

function automatic int sv_add(int a, int b);
  return a + b;
endfunction

function automatic real sv_identity(real x);
  return x;
endfunction

module tb;
  initial begin
    // sanity: call the functions from SV too
    int r;
    r = sv_add(3, 4);
    if (r === 7)
      $display("TEST PASS");
    else
      $display("TEST FAIL: sv_add(3,4)=%0d", r);
    $finish;
  end
endmodule
