// SIMCASE top=tb expect=pass
// DPI with string arguments — elaboration test.
import "DPI-C" function string dpi_toupper(string s);
import "DPI-C" function int    dpi_strlen(string s);

export "DPI-C" function sv_concat;
function automatic string sv_concat(string a, string b);
  return {a, b};
endfunction

module tb;
  initial begin
    // call the pure-SV export from SV to verify it works
    string r;
    r = sv_concat("foo", "bar");
    if (r == "foobar")
      $display("TEST PASS");
    else
      $display("TEST FAIL: sv_concat=%s", r);
    $finish;
  end
endmodule
