// SIMCASE top=tb expect=pass
// Advanced $sformatf: %0b, %h, %d zero-padding, %e %f %g for real
// xezim bug: %08d uses space padding instead of zero padding (outputs '      42' not '00000042')
module tb;
  int fails = 0;
  initial begin
    automatic string s;
    automatic real r;

    // Integer formatting
    s = $sformatf("%08d", 42);
    if (s != "00000042") begin
      $display("TEST FAIL: %%08d 42 expected '00000042', got '%s'", s); fails++;
    end

    s = $sformatf("%h", 32'hDEAD_BEEF);
    if (s != "deadbeef") begin
      $display("TEST FAIL: %%h expected 'deadbeef', got '%s'", s); fails++;
    end

    s = $sformatf("%b", 8'b1010_0101);
    if (s != "10100101") begin
      $display("TEST FAIL: %%b expected '10100101', got '%s'", s); fails++;
    end

    // Negative decimal — use %0d (minimal width) since %d width is implementation-defined
    s = $sformatf("%0d", -1);
    if (s != "-1") begin
      $display("TEST FAIL: %%0d -1 expected '-1', got '%s'", s); fails++;
    end

    // Real formatting
    r = 3.14159;
    s = $sformatf("%.2f", r);
    if (s != "3.14") begin
      $display("TEST FAIL: %%.2f 3.14159 expected '3.14', got '%s'", s); fails++;
    end

    // String in sformatf
    s = $sformatf("hello %s!", "world");
    if (s != "hello world!") begin
      $display("TEST FAIL: %%s expected 'hello world!', got '%s'", s); fails++;
    end

    if (fails == 0) $display("TEST PASS");
    $finish;
  end
endmodule
